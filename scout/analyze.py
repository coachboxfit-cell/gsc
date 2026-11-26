"""Step 3: Claude studies every post, then each account, then writes ideas for GSC."""
import base64
import json
import os
import statistics

import anthropic

from . import prompts

MODEL = os.environ.get("SCOUT_MODEL", "claude-opus-5-5")
_client = None


class AnalyzeError(Exception):
    pass


def enabled():
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def client():
    global _client
    if _client is None:
        _client = anthropic.Anthropic(max_retries=4)
    return _client


def _use_fallbacks():
    return os.environ.get("SCOUT_FALLBACKS", "1") != "0"


def call_json(system, content, schema, effort="medium", max_tokens=16000):
    """One Claude request whose answer must match `schema`. Streams, so long
    answers (the idea board) never hit HTTP timeouts."""
    kwargs = dict(
        model=MODEL,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": content}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
    )
    if _use_fallbacks():
        # If a safety classifier declines, the API retries on a fallback model.
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    try:
        with client().beta.messages.stream(**kwargs) as stream:
            msg = stream.get_final_message()
    except anthropic.BadRequestError as e:
        if _use_fallbacks() and "fallback" in str(e).lower():
            os.environ["SCOUT_FALLBACKS"] = "0"
            return call_json(system, content, schema, effort, max_tokens)
        raise AnalyzeError(f"Claude rejected the request: {e}")
    except anthropic.AuthenticationError:
        raise AnalyzeError("ANTHROPIC_API_KEY is invalid")
    except anthropic.RateLimitError as e:
        raise AnalyzeError(f"Rate limited by Claude API: {e}")
    except anthropic.APIConnectionError as e:
        raise AnalyzeError(f"Could not reach the Claude API: {e}")
    except anthropic.APIStatusError as e:
        raise AnalyzeError(f"Claude API error {e.status_code}: {e}")

    if msg.stop_reason == "refusal":
        raise AnalyzeError("Claude declined to analyse this item")
    if msg.stop_reason == "max_tokens":
        raise AnalyzeError("Answer was cut off (max_tokens)")
    text = "".join(b.text for b in msg.content if b.type == "text")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise AnalyzeError(f"Claude returned invalid JSON: {e}")


# ---------------------------------------------------------------- metrics
def engagement(rec):
    return max(rec.get("likes") or 0, 0) + max(rec.get("comments") or 0, 0)


def add_metrics(records, followers):
    """Engagement rate and a 'performance multiplier' vs the account's own median,
    so a 3x post on a small account is comparable to a 3x post on a huge one."""
    engs = [engagement(r) for r in records]
    med = statistics.median(engs) if engs else 0
    views = [r["views"] for r in records if r.get("views")]
    med_views = statistics.median(views) if views else 0
    for r in records:
        e = engagement(r)
        r["metrics"] = {
            "engagement": e,
            "engagement_rate": round(e / followers * 100, 3) if followers else None,
            "perf_multiplier": round(e / med, 2) if med else None,
            "views_multiplier": round(r["views"] / med_views, 2) if r.get("views") and med_views else None,
        }
    return records


# ---------------------------------------------------------------- per post
def _image_block(path):
    data = path.read_bytes()
    if data[:3] == b"\xff\xd8\xff":
        mt = "image/jpeg"
    elif data[:8] == b"\x89PNG\r\n\x1a\n":
        mt = "image/png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        mt = "image/webp"
    else:
        return None
    if len(data) > 4_500_000:
        return None
    return {"type": "image", "source": {"type": "base64", "media_type": mt, "data": base64.b64encode(data).decode()}}


def analyze_post(rec, account, profile, images, brand_context):
    """`images`: (label, path) pairs, e.g. cover, carousel slides, video frames."""
    content = []
    for label, p in images:
        if p.exists():
            blk = _image_block(p)
            if blk:
                content.append({"type": "text", "text": label + ":"})
                content.append(blk)
    content.append({"type": "text", "text": prompts.post_prompt(rec, account, profile, brand_context)})
    return call_json(prompts.POST_SYSTEM, content, prompts.POST_SCHEMA, effort="medium")


# ---------------------------------------------------------------- per account
def summarize_account(account, profile, records, brand_context):
    text = prompts.account_prompt(account, profile, records, brand_context)
    schema = prompts.GSC_SCHEMA if account["group"] == "home" else prompts.ACCOUNT_SCHEMA
    system = prompts.GSC_SYSTEM if account["group"] == "home" else prompts.ACCOUNT_SYSTEM
    return call_json(system, [{"type": "text", "text": text}], schema, effort="high")


# ---------------------------------------------------------------- ideas
def video_ids(posts):
    return {p["id"] for p in posts if p.get("media", {}).get("video") or p.get("is_video")}


def validate_ideas(ideas, posts):
    """Every idea must point at a real reference video from the dataset.
    `posts` should be the competitor posts: GSC's own posts don't count as inspiration."""
    ids = {p["id"] for p in posts}
    vids = video_ids(posts)
    kept, dropped = [], []
    for idea in ideas:
        refs = [idea.get("primary_reference") or {}] + list(idea.get("other_references") or [])
        refs = [r for r in refs if r.get("post_id") in ids]
        video_refs = [r for r in refs if r["post_id"] in vids]
        if not video_refs:
            dropped.append(idea)
            continue
        primary = video_refs[0]
        idea["primary_reference"] = primary
        idea["other_references"] = [r for r in refs if r is not primary]
        kept.append(idea)
    return kept, dropped


def generate_ideas(report_posts, summaries, gsc_summary, brand_context, n=18, brief=None):
    competitor_posts = [p for p in report_posts if p["group"] != "home" and p.get("analysis")]
    gsc_posts = [p for p in report_posts if p["group"] == "home" and p.get("analysis")]
    text = prompts.ideas_prompt(competitor_posts, gsc_posts, summaries, gsc_summary, brand_context, n, brief)
    out = call_json(prompts.IDEAS_SYSTEM, [{"type": "text", "text": text}], prompts.IDEAS_SCHEMA,
                    effort="high", max_tokens=64000)
    kept, dropped = validate_ideas(out.get("ideas", []), competitor_posts)
    if dropped and competitor_posts:
        # One repair round: ask for replacements that cite valid reference videos.
        fix = prompts.repair_prompt(dropped, sorted(video_ids(competitor_posts)))
        out2 = call_json(prompts.IDEAS_SYSTEM, [{"type": "text", "text": text}, {"type": "text", "text": fix}],
                         prompts.IDEAS_SCHEMA, effort="high", max_tokens=32000)
        more, _ = validate_ideas(out2.get("ideas", []), competitor_posts)
        kept += more
    return {"themes_summary": out.get("themes_summary", ""), "ideas": kept, "dropped": len(dropped)}

"""Prompts and JSON schemas for Claude."""
import json

FORMATS = [
    "talking-head", "skit", "ugc-testimonial", "product-demo", "b-roll-montage", "meme",
    "text-on-screen", "carousel-educational", "carousel-meme", "static-product",
    "static-lifestyle", "founder-story", "street-interview", "trend-audio", "tutorial",
    "behind-the-scenes", "creator-collab", "giveaway", "announcement", "other",
]
PILLARS = [
    "education", "entertainment", "product", "social-proof", "lifestyle", "community",
    "promo", "founder", "culture-trend",
]
HOOK_TYPES = [
    "question", "bold-claim", "relatable-pain", "pattern-interrupt", "curiosity-gap", "stat",
    "visual-shock", "trend-sound", "humor", "direct-callout", "none",
]


def _obj(props, required=None):
    return {"type": "object", "properties": props, "required": required or list(props),
            "additionalProperties": False}


S = {"type": "string"}
I = {"type": "integer"}
SA = {"type": "array", "items": S}

POST_SCHEMA = _obj({
    "emoji": {"type": "string", "description": "One emoji that captures the vibe of the post"},
    "one_liner": {"type": "string", "description": "A punchy, fun one-sentence summary (max 20 words)"},
    "format": {"type": "string", "enum": FORMATS},
    "format_label": {"type": "string", "description": "2-4 word human label for the format"},
    "content_pillar": {"type": "string", "enum": PILLARS},
    "topic": S,
    "hook": _obj({
        "text": {"type": "string", "description": "The opening line/visual in the first ~3 seconds or first slide"},
        "type": {"type": "string", "enum": HOOK_TYPES},
        "strength": {"type": "integer", "description": "1-10"},
    }),
    "structure": {"type": "array", "items": S, "description": "Beat-by-beat breakdown, 3-7 beats"},
    "visual_style": S,
    "on_screen_text": {"type": "string", "description": "Text overlays seen in the frames/slides, quoted"},
    "audio": {"type": "string", "description": "Voiceover / music / trending sound / silence"},
    "tone": SA,
    "product_role": {"type": "string", "enum": ["hero", "supporting", "cameo", "absent"]},
    "cta": S,
    "why_it_works": S,
    "weaknesses": S,
    "gsc_takeaway": {"type": "string", "description": "What Get Smart Caffeine can borrow from this post, concretely"},
    "gsc_fit": {"type": "integer", "description": "1-10: how well this idea would transfer to Get Smart Caffeine"},
    "scene_by_scene": {"type": "array", "description": "For videos: a log of the WHOLE video from first to last frame, one entry per shot or beat. Empty for photos/carousels without video.",
                       "items": _obj({"t": {"type": "number", "description": "start time in seconds"},
                                      "visual": S, "on_screen_text": S, "audio": S})},
})

ACCOUNT_SCHEMA = _obj({
    "vibe_emoji": S,
    "positioning": S,
    "voice": S,
    "signature_formats": SA,
    "content_mix": {"type": "array", "items": _obj({"pillar": {"type": "string", "enum": PILLARS}, "share_pct": I})},
    "posting_cadence": S,
    "hooks_that_work": SA,
    "best_post_id": S,
    "best_post_why": S,
    "lessons_for_gsc": SA,
    "steal_this": {"type": "string", "description": "The single most stealable tactic for GSC"},
    "avoid": S,
})

GSC_SCHEMA = _obj({
    "vibe_emoji": S,
    "what_gsc_posts_now": S,
    "positioning": S,
    "voice": S,
    "current_formats": SA,
    "content_mix": {"type": "array", "items": _obj({"pillar": {"type": "string", "enum": PILLARS}, "share_pct": I})},
    "posting_cadence": S,
    "strengths": SA,
    "gaps": SA,
    "best_post_id": S,
    "best_post_why": S,
    "opportunities": SA,
})

REF = _obj({"post_id": {"type": "string", "description": "Exact id from the dataset, e.g. magicmind/C1a2B3c"},
            "what_to_borrow": S})

IDEAS_SCHEMA = _obj({
    "themes_summary": {"type": "string", "description": "3-5 sentences: the big patterns across the competitor set and how GSC should respond"},
    "ideas": {"type": "array", "items": _obj({
        "title": S,
        "emoji": S,
        "format": {"type": "string", "enum": FORMATS},
        "pillar": {"type": "string", "enum": PILLARS},
        "hook": {"type": "string", "description": "Exact first line / first 3 seconds"},
        "concept": S,
        "script_beats": SA,
        "shot_list": SA,
        "on_screen_text": SA,
        "caption": S,
        "hashtags": SA,
        "cta": S,
        "why_for_gsc": S,
        "primary_reference": REF,
        "other_references": {"type": "array", "items": REF},
        "effort": {"type": "string", "enum": ["low", "medium", "high"]},
        "predicted_impact": {"type": "string", "enum": ["solid", "strong", "breakout"]},
        "series_potential": S,
    })},
})

# ---------------------------------------------------------------- systems
POST_SYSTEM = """You are a sharp, playful social media strategist studying Instagram posts for \
Get Smart Caffeine (GSC). For videos you are shown every frame in order with the speech lined up, \
so you watch the whole video, not just its cover. You break down exactly what a post does - the hook, the beats, the \
format, the audio, the on-screen text - and why it does or does not perform. Base every claim on \
the images, caption, transcript and numbers you are given; if something is not visible, say so \
rather than guessing. Keep each field tight and specific (no generic marketing filler)."""

ACCOUNT_SYSTEM = """You are a social media strategist. You have just studied an account's latest \
posts one by one. Summarise the account's playbook and what Get Smart Caffeine should learn from \
it. Cite post ids exactly as given. Be specific and evidence-based."""

GSC_SYSTEM = """You are a social media strategist auditing Get Smart Caffeine's own Instagram. \
Describe honestly what they post today, what works, and where the gaps are, so new content ideas \
build on their real starting point. Cite post ids exactly as given."""

IDEAS_SYSTEM = """You are the creative lead for Get Smart Caffeine's Instagram. You have studied \
every recent post of the brand and of its competitors and inspirations. Write post ideas GSC can \
actually shoot, each one grounded in a specific reference post that already worked for someone \
else. Rules:
- Every idea MUST have a primary_reference whose post_id is a competitor VIDEO post copied exactly \
from the "EVERY COMPETITOR POST STUDIED" list (ids marked [VIDEO]) - never a GSC post. Prefer \
references with a high performance multiplier.
- Adapt, don't copy: explain what to borrow from the reference and how to make it GSC's own.
- Fit GSC's current voice and fill the gaps found in the GSC audit.
- Mix formats, pillars and effort levels; include a few low-effort quick wins.
- Keep claims about caffeine/health responsible - no medical claims."""


# ---------------------------------------------------------------- builders
def _fmt_num(n):
    if n is None:
        return "n/a"
    return f"{n:,}"


def post_prompt(rec, account, profile, brand_context):
    m = rec.get("metrics", {})
    t = rec.get("transcript") or {}
    lines = [
        f"BRAND CONTEXT (who we are making ideas for):\n{brand_context}\n",
        f"ACCOUNT: @{account['handle']} ({account['name']}) - {_fmt_num(profile.get('followers'))} followers",
        f"Bio: {profile.get('biography') or 'n/a'}",
        f"POST: {rec['id']}  |  {rec['kind']}  |  posted {rec['date'][:10]}",
        f"Likes {_fmt_num(rec.get('likes'))}, comments {_fmt_num(rec.get('comments'))}, "
        f"views {_fmt_num(rec.get('views'))}, duration {rec.get('duration') or 'n/a'}s",
        f"Performance vs this account's median engagement: {m.get('perf_multiplier') or 'n/a'}x"
        f"  (engagement rate {m.get('engagement_rate') or 'n/a'}%)",
        f"Pinned: {rec.get('is_pinned')}  Paid partnership: {rec.get('is_sponsored')}",
        f"\nCAPTION:\n{rec.get('caption') or '(no caption)'}",
        f"\nALT TEXT (Instagram auto-description): {rec.get('alt_text') or 'n/a'}",
    ]
    if rec.get("is_video") or rec["kind"] == "carousel":
        if t.get("text"):
            lines.append(f"\nTRANSCRIPT (speech in the video):\n{t['text']}")
            if t.get("first_3s"):
                lines.append(f"First 3 seconds spoken: {t['first_3s']}")
        else:
            lines.append("\nTRANSCRIPT: (no speech detected / not transcribed)")
        if t.get("audio_events"):
            lines.append(f"Audio events: {', '.join(t['audio_events'])}")
    comments = [c for c in (rec.get("top_comments") or []) if c.get("text")]
    if comments:
        lines.append("\nTOP COMMENTS (audience reaction):")
        lines.extend(f"- {c['text'][:200]} ({c.get('likes') or 0} likes)" for c in comments[:10])
    lines.append("\nThe images above are labelled: the cover, every carousel slide in order, and for each video "
                 "EVERY frame from start to finish (one per second plus each new shot), each with its timestamp "
                 "and what is being said at that moment. Watch the whole video this way: the hook in the first "
                 "seconds, every cut, on-screen text, pacing, how it ends. Fill scene_by_scene for the entire "
                 "video, first frame to last.")
    lines.append("Break this post down.")
    return "\n".join(lines)


def _post_digest(p, with_takeaway=True):
    a = p.get("analysis") or {}
    m = p.get("metrics") or {}
    tag = "[VIDEO]" if p.get("is_video") or p.get("media", {}).get("video") else "[" + p["kind"].upper() + "]"
    hook = (a.get("hook") or {}).get("text", "")
    parts = [
        f"{p['id']} {tag} {p['date'][:10]} perf={m.get('perf_multiplier')}x likes={p.get('likes')} views={p.get('views')}",
        f"  format={a.get('format')} pillar={a.get('content_pillar')} hook=\"{hook}\"",
        f"  why={a.get('why_it_works')}",
    ]
    if with_takeaway:
        parts.append(f"  gsc_takeaway={a.get('gsc_takeaway')} gsc_fit={a.get('gsc_fit')}")
    return "\n".join(parts)


def account_prompt(account, profile, records, brand_context):
    head = (f"BRAND CONTEXT:\n{brand_context}\n\nACCOUNT @{account['handle']} ({account['name']}), "
            f"{_fmt_num(profile.get('followers'))} followers. Bio: {profile.get('biography') or 'n/a'}\n"
            f"Latest {len(records)} posts, newest first:\n")
    body = "\n".join(_post_digest(r) for r in records if r.get("analysis"))
    return head + body


def ideas_prompt(competitor_posts, gsc_posts, summaries, gsc_summary, brand_context, n, brief):
    out = [f"BRAND CONTEXT:\n{brand_context}\n"]
    out.append("GSC AUDIT (their current Instagram):\n" + json.dumps(gsc_summary or {}, ensure_ascii=False, indent=1))
    if gsc_posts:
        out.append("\nGSC RECENT POSTS:\n" + "\n".join(_post_digest(p, False) for p in gsc_posts))
    out.append("\nACCOUNT PLAYBOOKS:")
    for handle, s in summaries.items():
        if s:
            out.append(f"@{handle}: steal_this={s.get('steal_this')} | signature={s.get('signature_formats')} "
                       f"| lessons={s.get('lessons_for_gsc')}")
    out.append("\nEVERY COMPETITOR POST STUDIED (id, type, performance multiplier vs that account's median):")
    out.extend(_post_digest(p) for p in competitor_posts)
    ask = f"\nWrite {n} Instagram post ideas for Get Smart Caffeine."
    if brief:
        ask += f"\nSPECIAL BRIEF FROM THE TEAM: {brief}"
    out.append(ask)
    return "\n".join(out)


def repair_prompt(dropped, video_ids):
    titles = ", ".join(d.get("title", "?") for d in dropped)
    return (f"These ideas were rejected because their references were not valid VIDEO post ids from the "
            f"dataset: {titles}. Write {len(dropped)} replacement ideas. Valid video ids: {', '.join(video_ids)}")

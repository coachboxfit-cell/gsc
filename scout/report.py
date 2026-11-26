"""Assemble everything Scout knows into data/report.json (+ report.js for file:// viewing)."""
import json
import time

from . import accounts as acc_mod
from . import paths
from .progress import read_json, write_json_atomic


def load_posts(handle):
    d = paths.POSTS / handle
    if not d.exists():
        return []
    posts = [read_json(p) for p in d.glob("*.json")]
    posts = [p for p in posts if p]
    posts.sort(key=lambda p: p["date"], reverse=True)
    return posts


def coverage(posts, target, account_state):
    return {
        "target": target,
        "fetched": len(posts),
        "videos": sum(1 for p in posts if p.get("media", {}).get("video")),
        "watched": sum(1 for p in posts if p.get("media", {}).get("watch")
                       and all(w and w.get("complete") for w in p["media"]["watch"])),
        "transcribed": sum(1 for p in posts if p.get("transcript") is not None),
        "analyzed": sum(1 for p in posts if p.get("analysis")),
        "state": (account_state or {}).get("state", "not run"),
        "error": (account_state or {}).get("error"),
    }


def build(limit=None, model=None):
    progress = read_json(paths.PROGRESS, {}) or {}
    limit = limit or progress.get("limit") or 15
    acc_states = progress.get("accounts", {})
    out_accounts, out_posts = [], []
    for a in acc_mod.all_accounts():
        h = a["handle"]
        posts = load_posts(h)[:limit]
        profile = read_json(paths.PROFILES / f"{h}.json")
        summary = read_json(paths.SUMMARIES / f"{h}.json")
        out_accounts.append({
            **a,
            "group_label": acc_mod.GROUPS[a["group"]],
            "profile": profile,
            "summary": summary,
            "coverage": coverage(posts, limit, acc_states.get(h)),
            "post_ids": [p["id"] for p in posts],
        })
        for p in posts:
            out_posts.append({**p, "group": a["group"], "color": a["color"], "name": a["name"]})

    ideas = read_json(paths.IDEAS, {"themes_summary": "", "ideas": []}) or {}
    extra = read_json(paths.EXTRA_IDEAS, []) or []
    all_ideas = list(ideas.get("ideas", []))
    for batch in extra:
        for idea in batch.get("ideas", []):
            all_ideas.append({**idea, "brief": batch.get("brief")})

    competitor = [p for p in out_posts if p["group"] != "home"]
    report = {
        "generated_at": time.time(),
        "model": model,
        "limit": limit,
        "groups": acc_mod.GROUPS,
        "accounts": out_accounts,
        "posts": out_posts,
        "ideas": {"themes_summary": ideas.get("themes_summary", ""), "items": all_ideas},
        "stats": {
            "accounts": len(out_accounts),
            "accounts_complete": sum(1 for a in out_accounts if a["coverage"]["analyzed"] >= min(limit, a["coverage"]["fetched"]) and a["coverage"]["fetched"] > 0),
            "posts": len(out_posts),
            "competitor_posts": len(competitor),
            "videos": sum(1 for p in out_posts if p.get("media", {}).get("video")),
            "watched": sum(a["coverage"]["watched"] for a in out_accounts),
            "transcribed": sum(1 for p in out_posts if (p.get("transcript") or {}).get("text")),
            "analyzed": sum(1 for p in out_posts if p.get("analysis")),
            "ideas": len(all_ideas),
        },
    }
    write_json_atomic(paths.REPORT_JSON, report)
    paths.REPORT_JS.write_text("window.SCOUT_REPORT = " + json.dumps(report, ensure_ascii=False, default=str) + ";\n",
                               encoding="utf-8")
    return report

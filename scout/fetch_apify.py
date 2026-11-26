"""Instagram via Apify's Instagram Scraper (apify/instagram-scraper).

Used when APIFY_TOKEN is set. Cloud servers can't browse Instagram directly
(it shows them a login wall), so on a hosted deployment Apify does the
fetching and Scout downloads the media from the links Apify returns.

Same interface as the Instaloader backend in fetch.py:
make_loader, fetch_profile, latest_posts, post_record, download_media.
"""
import os
from datetime import datetime, timezone

import requests

from . import paths
from .fetch import MAX_SLIDES, FetchError

ACTOR = os.environ.get("APIFY_ACTOR", "apify~instagram-scraper")
RUN_URL = f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def _first(d, *keys, default=None):
    """Apify has renamed a few fields over time; accept any known spelling."""
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


def make_loader():
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        raise FetchError("APIFY_TOKEN is not set")
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {token}"
    return s, "Apify Instagram Scraper"


def _run(session, run_input, timeout_s=290):
    try:
        r = session.post(RUN_URL, params={"timeout": timeout_s, "format": "json"}, json=run_input,
                         timeout=timeout_s + 30)
    except requests.RequestException as e:
        raise FetchError(f"Could not reach Apify: {e}")
    if r.status_code == 401:
        raise FetchError("Apify rejected the token (APIFY_TOKEN)")
    if r.status_code == 402:
        raise FetchError("Apify says the account is out of credit")
    if r.status_code == 408:
        raise FetchError("Apify took too long for this account; try again")
    if r.status_code >= 400:
        raise FetchError(f"Apify error {r.status_code}: {r.text[:200]}")
    items = r.json()
    if not isinstance(items, list):
        raise FetchError("Apify returned an unexpected response")
    errors = [i for i in items if isinstance(i, dict) and i.get("error")]
    good = [i for i in items if isinstance(i, dict) and not i.get("error")]
    if errors and not good:
        e = errors[0]
        raise FetchError(f"Apify: {e.get('errorDescription') or e.get('error')}")
    return good


def fetch_profile(session, handle):
    items = _run(session, {
        "directUrls": [f"https://www.instagram.com/{handle}/"],
        "resultsType": "details",
        "resultsLimit": 1,
    })
    if not items:
        raise FetchError(f"@{handle} not found (renamed?)")
    p = items[0]
    if p.get("private"):
        raise FetchError(f"@{handle} is private")
    info = {
        "handle": handle,
        "full_name": _first(p, "fullName", "full_name"),
        "biography": _first(p, "biography", "bio", default=""),
        "followers": _first(p, "followersCount", "followers", default=0) or 0,
        "following": _first(p, "followsCount", "followingCount"),
        "posts_count": _first(p, "postsCount", "mediaCount"),
        "is_verified": bool(_first(p, "verified", "isVerified", default=False)),
        "external_url": _first(p, "externalUrl", "external_url"),
        "profile_pic_url": None,
        "category": _first(p, "businessCategoryName", "category"),
    }
    return {"handle": handle, "session": session}, info


def latest_posts(profile, limit):
    """`profile` is what fetch_profile returned as its first value."""
    handle, session = profile["handle"], profile["session"]
    items = _run(session, {
        "directUrls": [f"https://www.instagram.com/{handle}/"],
        "resultsType": "posts",
        "resultsLimit": limit + 3,  # pinned posts come first even when old
        "addParentData": False,
    })
    posts = [i for i in items if _first(i, "shortCode", "shortcode")]
    if items and not posts:
        raise FetchError("Apify's post format changed: no shortCode field. Run `python -m scout check-apify`.")
    posts.sort(key=lambda i: _ts(i), reverse=True)
    return posts[:limit]


def _ts(i):
    t = _first(i, "timestamp", "takenAt", "taken_at_timestamp")
    if isinstance(t, (int, float)):
        return datetime.fromtimestamp(t, tz=timezone.utc).isoformat()
    return str(t or "")


def _kind(i):
    t = str(_first(i, "type", "productType", default="")).lower()
    if t in ("sidecar", "carousel", "graphsidecar") or _first(i, "childPosts", "children"):
        return "carousel"
    if t in ("video", "graphvideo", "clips", "reel") or _first(i, "videoUrl"):
        product = str(_first(i, "productType", default="clips")).lower()
        return "video" if product in ("igtv", "feed") and t != "clips" else "reel"
    return "image"


def post_record(i, handle):
    sc = _first(i, "shortCode", "shortcode")
    kind = _kind(i)
    is_video = kind in ("reel", "video")
    return {
        "id": f"{handle}/{sc}",
        "handle": handle,
        "shortcode": sc,
        "url": f"https://www.instagram.com/p/{sc}/",
        "date": _ts(i),
        "kind": kind,
        "is_video": is_video,
        "likes": max(_first(i, "likesCount", "likes", default=0) or 0, 0),
        "comments": max(_first(i, "commentsCount", "comments", default=0) or 0, 0),
        "views": _first(i, "videoViewCount", "videoPlayCount") if is_video else None,
        "plays": _first(i, "videoPlayCount") if is_video else None,
        "duration": _first(i, "videoDuration") if is_video else None,
        "caption": _first(i, "caption", default="") or "",
        "hashtags": _first(i, "hashtags", default=[]) or [],
        "mentions": _first(i, "mentions", default=[]) or [],
        "alt_text": _first(i, "alt", "accessibilityCaption"),
        "is_pinned": bool(_first(i, "isPinned", "pinned", default=False)),
        "is_sponsored": bool(_first(i, "isSponsored", "paidPartnership", default=False)),
        "top_comments": [{"text": c.get("text", ""), "likes": c.get("likesCount") or 0}
                         for c in (_first(i, "latestComments", default=[]) or []) if isinstance(c, dict)][:10],
        "media": {"video": None, "thumb": None, "slides": []},
        "transcript": None,
        "analysis": None,
    }


def _download(session, url, dest):
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    if not (isinstance(url, str) and url.startswith("https://")):
        raise FetchError("missing media link")
    # Plain request (no Apify token) for Instagram's CDN.
    r = requests.get(url, headers={"User-Agent": UA}, timeout=120, stream=True)
    if r.status_code != 200:
        raise FetchError(f"media download failed ({r.status_code})")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with open(tmp, "wb") as fh:
        for chunk in r.iter_content(1 << 16):
            fh.write(chunk)
    tmp.replace(dest)
    return dest


def download_media(session, i, rec):
    d = paths.media_dir(rec["handle"])
    sc = rec["shortcode"]
    media = rec["media"]
    cover = _first(i, "displayUrl", "thumbnailUrl", "imageUrl") or (_first(i, "images", default=[]) or [None])[0]
    media["thumb"] = paths.media_url(_download(session, cover, d / f"{sc}.jpg"))
    if rec["kind"] == "carousel":
        children = _first(i, "childPosts", "children", default=[]) or []
        if children:
            for k, c in enumerate(children[:MAX_SLIDES]):
                img_url = _first(c, "displayUrl", "imageUrl")
                img = _download(session, img_url, d / f"{sc}_{k}.jpg") if img_url else None
                vurl = _first(c, "videoUrl")
                if vurl:
                    vid = _download(session, vurl, d / f"{sc}_{k}.mp4")
                    media["slides"].append({"type": "video", "src": paths.media_url(vid),
                                            "poster": paths.media_url(img) if img else media["thumb"]})
                elif img:
                    media["slides"].append({"type": "image", "src": paths.media_url(img)})
        else:  # some versions only give an `images` list
            for k, u in enumerate((_first(i, "images", default=[]) or [])[:MAX_SLIDES]):
                media["slides"].append({"type": "image", "src": paths.media_url(_download(session, u, d / f"{sc}_{k}.jpg"))})
        first_video = next((s for s in media["slides"] if s["type"] == "video"), None)
        if first_video:
            media["video"] = first_video["src"]
    elif rec["is_video"] and _first(i, "videoUrl"):
        media["video"] = paths.media_url(_download(session, i["videoUrl"], d / f"{sc}.mp4"))
    return rec


def check(handle="magicmind"):
    """Fetch one account and show how Scout reads it (first-deploy sanity check)."""
    s, _ = make_loader()
    profile, info = fetch_profile(s, handle)
    posts = latest_posts(profile, 3)
    out = {"profile": info, "posts": [post_record(p, handle) for p in posts],
           "raw_post_fields": sorted(posts[0].keys()) if posts else []}
    for rec, p in zip(out["posts"], posts):
        rec["media_links"] = {"cover": bool(_first(p, "displayUrl", "thumbnailUrl", "images")),
                              "video": bool(_first(p, "videoUrl")),
                              "children": len(_first(p, "childPosts", "children", default=[]) or [])}
    return out

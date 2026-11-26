"""Step 1: fetch the latest posts of an Instagram account (with Instaloader).

Instagram rate-limits anonymous visitors hard, so log in once with your own
account (see README) and Scout reuses that session.
"""
import json
import os
import random
import shutil
import subprocess
import time
from datetime import timezone
from urllib.parse import unquote

import instaloader
from instaloader import exceptions as igx

from . import paths

MAX_SLIDES = 20  # Instagram's maximum carousel length, so every slide is kept
MAX_COMMENTS = 10  # top comments read per post (audience reaction)
FRAME_TIMES = (0.3, 1.0, 2.0, 3.0)  # the hook: first three seconds
EXTRA_FRAMES = 6  # plus frames spread over the rest of the video


class FetchError(Exception):
    """Account-level failure with a human-friendly reason."""


def backend_name():
    """Apify when APIFY_TOKEN is set (needed on cloud servers), else Instaloader."""
    choice = os.environ.get("SCOUT_FETCHER", "").lower()
    if choice in ("apify", "instaloader"):
        return choice
    return "apify" if os.environ.get("APIFY_TOKEN") else "instaloader"


def backend():
    """The module that fetches Instagram: make_loader, fetch_profile, latest_posts,
    post_record, download_media."""
    import sys
    if backend_name() == "apify":
        from . import fetch_apify
        return fetch_apify
    return sys.modules[__name__]


def make_loader():
    L = instaloader.Instaloader(
        sleep=True,
        quiet=True,
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        save_metadata=False,
        compress_json=False,
        max_connection_attempts=3,
        request_timeout=120,
    )
    username = os.environ.get("IG_USERNAME", "").strip()
    session_file = os.environ.get("IG_SESSION_FILE", "").strip() or None
    sessionid = os.environ.get("IG_SESSIONID", "").strip()
    if sessionid:
        # Cookie copied from a logged-in browser. ds_user_id is the prefix of sessionid.
        sid = unquote(sessionid)
        cookies = {"sessionid": sid, "ds_user_id": sid.split(":")[0]}
        if os.environ.get("IG_CSRFTOKEN"):
            cookies["csrftoken"] = os.environ["IG_CSRFTOKEN"].strip()
        L.load_session(username or "scout", cookies)
        mode = "browser cookie"
    elif username:
        try:
            L.load_session_from_file(username, session_file)
            mode = f"session of @{username}"
        except FileNotFoundError:
            raise FetchError(
                f"No saved Instagram session for @{username}. Run:  instaloader --login {username}"
            )
    else:
        mode = "anonymous (expect rate limits - see README)"
    return L, mode


def _iso(dt):
    return dt.replace(tzinfo=timezone.utc).isoformat() if dt.tzinfo is None else dt.isoformat()


def fetch_profile(L, handle):
    try:
        profile = instaloader.Profile.from_username(L.context, handle)
    except igx.ProfileNotExistsException:
        raise FetchError(f"@{handle} does not exist (renamed?)")
    except igx.LoginRequiredException:
        raise FetchError("Instagram wants a login. Set IG_USERNAME (see README).")
    except (igx.ConnectionException, igx.QueryReturnedBadRequestException) as e:
        raise FetchError(f"Instagram refused the request: {e}")
    if profile.is_private and not profile.followed_by_viewer:
        raise FetchError(f"@{handle} is private")
    info = {
        "handle": handle,
        "full_name": profile.full_name,
        "biography": profile.biography,
        "followers": profile.followers,
        "following": profile.followees,
        "posts_count": profile.mediacount,
        "is_verified": profile.is_verified,
        "external_url": profile.external_url,
        "profile_pic_url": profile.profile_pic_url,
        "category": profile.business_category_name,
    }
    return profile, info


def latest_posts(profile, limit):
    """The `limit` most recent posts by date. Pinned posts are listed first by
    Instagram even when old, so we read a few extra and sort."""
    collected, pinned_seen = [], 0
    try:
        for post in profile.get_posts():
            pinned = _safe(lambda: post.is_pinned, False)
            collected.append(post)
            if pinned:
                pinned_seen += 1
            if len(collected) >= limit + pinned_seen and not pinned:
                break
    except igx.LoginRequiredException:
        if not collected:
            raise FetchError("Instagram wants a login to list posts. Set IG_USERNAME (see README).")
    except igx.ConnectionException as e:
        if not collected:
            raise FetchError(f"Instagram refused the post list: {e}")
    collected.sort(key=lambda p: p.date_utc, reverse=True)
    return collected[:limit]


def _safe(fn, default=None):
    try:
        return fn()
    except Exception:
        return default


def post_kind(post):
    if post.typename == "GraphSidecar":
        return "carousel"
    if post.is_video:
        product = _safe(lambda: post._field("product_type"), "")
        return "reel" if product == "clips" or product is None or product == "" else "video"
    return "image"


def post_record(post, handle):
    kind = post_kind(post)
    return {
        "id": f"{handle}/{post.shortcode}",
        "handle": handle,
        "shortcode": post.shortcode,
        "url": f"https://www.instagram.com/p/{post.shortcode}/",
        "date": _iso(post.date_utc),
        "kind": kind,
        "is_video": bool(post.is_video),
        "likes": _safe(lambda: post.likes, 0) or 0,
        "comments": _safe(lambda: post.comments, 0) or 0,
        "views": _safe(lambda: post.video_view_count, None) if post.is_video else None,
        "plays": _safe(lambda: post.video_play_count, None) if post.is_video else None,
        "duration": _safe(lambda: post.video_duration, None) if post.is_video else None,
        "caption": post.caption or "",
        "hashtags": _safe(lambda: post.caption_hashtags, []) or [],
        "mentions": _safe(lambda: post.caption_mentions, []) or [],
        "alt_text": _safe(lambda: post.accessibility_caption, None),
        "is_pinned": _safe(lambda: post.is_pinned, False),
        "is_sponsored": _safe(lambda: post.is_sponsored, False),
        "media": {"video": None, "thumb": None, "slides": []},
        "transcript": None,
        "analysis": None,
    }


def _download(L, url, dest):
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    resp = L.context.get_raw(url)
    L.context.write_raw(resp, str(dest))
    return dest


def download_media(L, post, rec):
    """Save the video/thumbnail (and carousel slides) locally so the dashboard
    can play them forever - Instagram's CDN links expire after a few days."""
    d = paths.media_dir(rec["handle"])
    sc = rec["shortcode"]
    media = rec["media"]
    media["thumb"] = paths.media_url(_download(L, post.url, d / f"{sc}.jpg"))
    if post.typename == "GraphSidecar":
        for i, node in enumerate(post.get_sidecar_nodes(0, MAX_SLIDES - 1)):
            img = _download(L, node.display_url, d / f"{sc}_{i}.jpg")
            slide = {"type": "image", "src": paths.media_url(img)}
            if node.is_video and node.video_url:
                vid = _download(L, node.video_url, d / f"{sc}_{i}.mp4")
                slide = {"type": "video", "src": paths.media_url(vid), "poster": paths.media_url(img)}
            media["slides"].append(slide)
        first_video = next((s for s in media["slides"] if s["type"] == "video"), None)
        if first_video:
            media["video"] = first_video["src"]
    elif post.is_video and post.video_url:
        media["video"] = paths.media_url(_download(L, post.video_url, d / f"{sc}.mp4"))
    if not rec.get("top_comments"):
        try:  # needs a logged-in session; skipped quietly otherwise
            import itertools
            rec["top_comments"] = [{"text": c.text, "likes": getattr(c, "likes_count", 0) or 0}
                                   for c in itertools.islice(post.get_comments(), MAX_COMMENTS)]
        except Exception:
            rec["top_comments"] = []
    return rec


def local_video_files(rec):
    """Absolute paths of every video in a post (single video or carousel videos)."""
    srcs = []
    if rec["kind"] == "carousel":
        srcs = [s["src"] for s in rec["media"]["slides"] if s["type"] == "video"]
    elif rec["media"].get("video"):
        srcs = [rec["media"]["video"]]
    return [paths.DATA / s[len("data/"):] for s in srcs]


def _local(url):
    return paths.DATA / url[len("data/"):]


def _duration(video):
    if not shutil.which("ffprobe"):
        return None
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)],
                         capture_output=True, text=True)
    try:
        return float(json.loads(out.stdout)["format"]["duration"])
    except (ValueError, KeyError, json.JSONDecodeError):
        return None


def extract_frames(rec):
    """Keyframes of the post's video so Claude sees what happens on screen:
    the first 3 seconds (the hook) plus frames spread over the rest."""
    if rec["media"].get("frames") or not rec["media"].get("video") or not shutil.which("ffmpeg"):
        return rec["media"].get("frames") or []
    video = _local(rec["media"]["video"])
    if not video.exists():
        return []
    dur = _duration(video) or rec.get("duration") or 0
    times = [t for t in FRAME_TIMES if not dur or t < dur]
    if dur > 4:
        step = (dur - 3.5) / (EXTRA_FRAMES + 1)
        times += [round(3.5 + step * (k + 1), 1) for k in range(EXTRA_FRAMES)]
    out_dir = paths.media_dir(rec["handle"]) / "frames"
    out_dir.mkdir(exist_ok=True)
    frames = []
    for t in times:
        dest = out_dir / f"{rec['shortcode']}_{t:05.1f}s.jpg"
        if not dest.exists():
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t), "-i", str(video),
                            "-frames:v", "1", "-vf", "scale=512:-2", "-q:v", "4", str(dest)],
                           capture_output=True)
        if dest.exists() and dest.stat().st_size > 0:
            frames.append({"t": t, "src": paths.media_url(dest)})
    rec["media"]["frames"] = frames
    return frames


def _small(path, width=768):
    """A downscaled copy for analysis (same detail for Claude, far fewer tokens)."""
    if not shutil.which("ffmpeg"):
        return path
    dest = path.with_name(path.stem + f"_w{width}.jpg")
    if not dest.exists():
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-vf",
                        f"scale='min({width},iw)':-2", "-q:v", "4", str(dest)], capture_output=True)
    return dest if dest.exists() and dest.stat().st_size > 0 else path


def analysis_images(rec):
    """(label, path) pairs Claude looks at for this post, in order."""
    out = []
    m = rec["media"]
    if m.get("thumb"):
        out.append(("Cover image", _small(_local(m["thumb"]))))
    if rec["kind"] == "carousel":
        for k, s in enumerate(m.get("slides") or []):
            src = (s.get("poster") or s["src"]) if s["type"] == "video" else s["src"]
            out.append((f"Slide {k + 1}{' (video slide, poster frame)' if s['type'] == 'video' else ''}",
                        _small(_local(src))))
    for f in m.get("frames") or []:
        out.append((f"Video frame at {f['t']}s", _local(f["src"])))
    return out[:30]


def local_image_files(rec, max_images=30):
    return [p for _, p in analysis_images(rec)][:max_images]


def polite_pause(seconds_range=(8, 20)):
    """Pause between accounts so Instagram doesn't flag the session."""
    time.sleep(random.uniform(*seconds_range))

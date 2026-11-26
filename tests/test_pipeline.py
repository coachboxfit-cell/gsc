"""End-to-end test of Scout with Instagram, ElevenLabs and Claude stubbed out.

Run:  python -m pytest -q tests
Set SCOUT_KEEP_TEST_DATA=/some/dir to keep the generated data (used for UI screenshots).
"""
import importlib
import json
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def scout(tmp_path, monkeypatch):
    data = Path(os.environ.get("SCOUT_KEEP_TEST_DATA") or tmp_path / "data")
    if data.exists():
        shutil.rmtree(data)
    monkeypatch.setenv("SCOUT_DATA_DIR", str(data))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    import scout.paths
    importlib.reload(scout.paths)
    import scout.progress, scout.report, scout.fetch, scout.analyze, scout.transcribe, scout.pipeline, scout.server
    for m in (scout.progress, scout.report, scout.fetch, scout.transcribe, scout.analyze, scout.pipeline, scout.server):
        importlib.reload(m)
    return scout


# ------------------------------------------------------------------ fakes
SAMPLE_VIDEO = None


def sample_video(path):
    """A tiny real mp4 with a test pattern + tone, so the UI has something to play."""
    global SAMPLE_VIDEO
    if SAMPLE_VIDEO is None or not SAMPLE_VIDEO.exists():
        src = path.parent / "_sample.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=360x640:d=3",
                        "-f", "lavfi", "-i", "sine=f=440:d=3", "-shortest", "-pix_fmt", "yuv420p", str(src)], check=True)
        SAMPLE_VIDEO = src
    shutil.copy(SAMPLE_VIDEO, path)


def sample_image(path, color):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={color}:s=360x450",
                    "-frames:v", "1", str(path)], check=True)


class FakePost:
    def __init__(self, handle, i, kind):
        self.shortcode = f"T{handle[:3].upper()}{i:02d}"
        self.date_utc = datetime(2026, 11, 20, tzinfo=timezone.utc) - timedelta(days=i)
        self.typename = {"reel": "GraphVideo", "image": "GraphImage", "carousel": "GraphSidecar"}[kind]
        self.is_video = kind == "reel"
        self.likes = 100 + (i * 37) % 400
        self.comments = 5 + i
        self.video_view_count = 2000 + i * 300 if self.is_video else None
        self.video_play_count = None
        self.video_duration = 14.0 if self.is_video else None
        self.caption = f"Test caption {i} for {handle} #focus"
        self.caption_hashtags = ["focus"]
        self.caption_mentions = []
        self.accessibility_caption = None
        self.is_pinned = i == 0
        self.is_sponsored = False
        self.url = "https://example.invalid/img.jpg"
        self.video_url = "https://example.invalid/v.mp4" if self.is_video else None

    def _field(self, *a):
        return "clips"

    def get_sidecar_nodes(self, start=0, end=-1):
        class N:
            is_video = False
            display_url = "https://example.invalid/s.jpg"
            video_url = None
        return [N(), N(), N()]


def install_fakes(scout, monkeypatch, n_posts=4, fail_handle=None):
    colors = ["orange", "deeppink", "teal", "gold", "purple", "dodgerblue"]

    monkeypatch.setattr(scout.fetch, "make_loader", lambda: (object(), "test loader"))

    def fake_profile(L, handle):
        if handle == fail_handle:
            raise scout.fetch.FetchError(f"@{handle} is private")
        return handle, {"handle": handle, "full_name": handle, "biography": f"bio of {handle}", "followers": 10000,
                        "following": 10, "posts_count": 99, "is_verified": False, "external_url": None,
                        "profile_pic_url": None, "category": None}
    monkeypatch.setattr(scout.fetch, "fetch_profile", fake_profile)
    kinds = ["reel", "image", "carousel", "reel"]
    monkeypatch.setattr(scout.fetch, "latest_posts",
                        lambda handle, limit: [FakePost(handle, i, kinds[i % 4]) for i in range(min(limit, n_posts))])

    def fake_download(L, post, rec):
        d = scout.paths.media_dir(rec["handle"])
        sc = rec["shortcode"]
        c = colors[hash(sc) % len(colors)]
        sample_image(d / f"{sc}.jpg", c)
        rec["media"]["thumb"] = scout.paths.media_url(d / f"{sc}.jpg")
        if post.typename == "GraphSidecar":
            for k in range(3):
                sample_image(d / f"{sc}_{k}.jpg", colors[(hash(sc) + k + 1) % len(colors)])
                rec["media"]["slides"].append({"type": "image", "src": scout.paths.media_url(d / f"{sc}_{k}.jpg")})
        elif post.is_video:
            sample_video(d / f"{sc}.mp4")
            rec["media"]["video"] = scout.paths.media_url(d / f"{sc}.mp4")
        return rec
    monkeypatch.setattr(scout.fetch, "download_media", fake_download)
    monkeypatch.setattr(scout.fetch, "polite_pause", lambda *a: None)

    def fake_transcribe(videos):
        assert all(Path(v).exists() for v in videos)
        return {"text": "Okay so here's the thing nobody tells you about the 3pm slump. Watch this.",
                "languages": ["en"], "audio_events": ["(upbeat music)"], "first_3s": "Okay so here's the thing",
                "videos": [{"segments": [{"start": 0.1, "end": 0.9, "text": "Okay so here's the thing"},
                                         {"start": 1.1, "end": 2.8, "text": "nobody tells you about the 3pm slump"}],
                            "events": [{"t": 2.2, "text": "(upbeat music)"}]} for _ in videos],
                "source": "elevenlabs"}
    monkeypatch.setattr(scout.transcribe, "transcribe_post", fake_transcribe)

    calls = {"post": 0, "account": 0, "ideas": 0}

    def fake_call_json(system, content, schema, effort="medium", max_tokens=16000):
        props = schema["properties"]
        if "hook" in props and "gsc_fit" in props:
            calls["post"] += 1
            return {"emoji": "⚡", "one_liner": "A relatable 3pm-slump skit with a snappy product reveal",
                    "format": "skit", "format_label": "POV skit", "content_pillar": "entertainment",
                    "topic": "afternoon slump", "hook": {"text": "POV: it's 3pm and your brain left the chat",
                                                          "type": "relatable-pain", "strength": 8},
                    "structure": ["Hook: slumped at desk", "Reach for strip", "Instant switch-on", "Logo + CTA"],
                    "visual_style": "Handheld, bright office", "on_screen_text": "POV: 3pm", "audio": "trending sound",
                    "tone": ["funny", "relatable"], "product_role": "hero", "cta": "Link in bio",
                    "why_it_works": "Instant recognition in the first second.", "weaknesses": "CTA is weak",
                    "gsc_takeaway": "Use a 3pm-slump POV with the strip as the switch.", "gsc_fit": 9,
                    "scene_by_scene": [{"t": 0.0, "visual": "Slumped at desk, head on keyboard", "on_screen_text": "POV: 3pm",
                                        "audio": "Okay so here's the thing"},
                                       {"t": 1.0, "visual": "Hand reaches for a strip", "on_screen_text": "",
                                        "audio": "nobody tells you about the 3pm slump"},
                                       {"t": 2.0, "visual": "Sits up, typing fast, logo end card", "on_screen_text": "Brain: back online",
                                        "audio": "upbeat music"}]}
        if "steal_this" in props:
            calls["account"] += 1
            return {"vibe_emoji": "🔥", "positioning": "Fun focus brand", "voice": "Cheeky", "signature_formats": ["POV skits"],
                    "content_mix": [{"pillar": "entertainment", "share_pct": 60}, {"pillar": "product", "share_pct": 40}],
                    "posting_cadence": "4x/week", "hooks_that_work": ["POV: 3pm"], "best_post_id": "x",
                    "best_post_why": "relatable", "lessons_for_gsc": ["Lead with the pain"], "steal_this": "POV slump skits",
                    "avoid": "Long intros"}
        if "what_gsc_posts_now" in props:
            calls["account"] += 1
            return {"vibe_emoji": "☕", "what_gsc_posts_now": "Mostly product shots", "positioning": "Smart caffeine",
                    "voice": "Clean", "current_formats": ["static product"],
                    "content_mix": [{"pillar": "product", "share_pct": 80}, {"pillar": "education", "share_pct": 20}],
                    "posting_cadence": "2x/week", "strengths": ["Clean visuals"], "gaps": ["No humour", "Few Reels"],
                    "best_post_id": "x", "best_post_why": "clear", "opportunities": ["Relatable Reels"]}
        calls["ideas"] += 1
        text = content[0]["text"]
        vids = [line.split()[0] for line in text.splitlines()
                if "[VIDEO]" in line and "/" in line.split()[0] and not line.startswith("getsmartcaffeine/")]
        assert vids, "ideas prompt must list video references"
        good = [{"title": f"Idea {k}", "emoji": "💡", "format": "skit", "pillar": "entertainment", "hook": "POV: 3pm",
                 "concept": "A skit", "script_beats": ["a", "b"], "shot_list": ["s1"], "on_screen_text": ["POV"],
                 "caption": "Brain back online.", "hashtags": ["focus"], "cta": "Try it", "why_for_gsc": "Fills humour gap",
                 "primary_reference": {"post_id": vids[k % len(vids)], "what_to_borrow": "The POV hook"},
                 "other_references": [], "effort": "low", "predicted_impact": "strong", "series_potential": "weekly"}
                for k in range(3)]
        bad = dict(good[0], title="Bad ref", primary_reference={"post_id": "nope/zzz", "what_to_borrow": "x"})
        return {"themes_summary": "Relatable humour wins.", "ideas": good + ([bad] if calls["ideas"] == 1 else [])}
    monkeypatch.setattr(scout.analyze, "call_json", fake_call_json)
    return calls


# ------------------------------------------------------------------ tests
def test_full_run(scout, monkeypatch):
    calls = install_fakes(scout, monkeypatch, n_posts=4, fail_handle="revvies")
    scout.pipeline.run(limit=4, n_ideas=3)
    rep = json.loads(scout.paths.REPORT_JSON.read_text())

    accounts = {a["handle"]: a for a in rep["accounts"]}
    assert len(accounts) == 17  # GSC + 16 brands
    assert rep["accounts"][0]["handle"] == "getsmartcaffeine"  # GSC studied first
    for h, a in accounts.items():
        if h == "revvies":
            assert a["coverage"]["state"] == "failed" and "private" in a["coverage"]["error"]
        else:
            assert a["coverage"]["analyzed"] == 4, h
            assert a["summary"], h

    # Every idea has a real reference video from the dataset; bad ref was replaced.
    post_ids = {p["id"]: p for p in rep["posts"]}
    assert rep["ideas"]["items"]
    for idea in rep["ideas"]["items"]:
        ref = post_ids[idea["primary_reference"]["post_id"]]
        assert ref["media"]["video"]
        assert ref["group"] != "home"  # inspiration comes from other brands, not GSC itself
    assert calls["ideas"] == 2  # main + repair round

    prog = json.loads(scout.paths.PROGRESS.read_text())
    assert prog["status"] == "done_with_errors"
    kinds = {e["kind"] for e in prog["events"]}
    assert {"post_fetched", "transcribed", "analyzed", "account_done", "ideas_ready"} <= kinds

    # Re-running reuses cached work: no new Claude calls for posts.
    before = calls["post"]
    scout.pipeline.run(handles=["magicmind"], limit=4, skip_ideas=True)
    assert calls["post"] == before


def test_metrics_and_validation(scout):
    recs = [{"likes": 100, "comments": 0, "views": 1000}, {"likes": 300, "comments": 0, "views": 3000},
            {"likes": 200, "comments": 0, "views": None}]
    scout.analyze.add_metrics(recs, followers=10000)
    assert [r["metrics"]["perf_multiplier"] for r in recs] == [0.5, 1.5, 1.0]
    assert recs[0]["metrics"]["engagement_rate"] == 1.0

    posts = [{"id": "a/1", "is_video": True, "media": {"video": "x"}}, {"id": "a/2", "is_video": False, "media": {}}]
    ideas = [
        {"title": "ok", "primary_reference": {"post_id": "a/1"}, "other_references": []},
        {"title": "image only", "primary_reference": {"post_id": "a/2"}, "other_references": []},
        {"title": "promote", "primary_reference": {"post_id": "a/2"}, "other_references": [{"post_id": "a/1"}]},
        {"title": "made up", "primary_reference": {"post_id": "zz/9"}, "other_references": []},
    ]
    kept, dropped = scout.analyze.validate_ideas(ideas, posts)
    assert [i["title"] for i in kept] == ["ok", "promote"]
    assert kept[1]["primary_reference"]["post_id"] == "a/1"
    assert [i["title"] for i in dropped] == ["image only", "made up"]


def test_server_serves_dashboard_and_ranges(scout, monkeypatch):
    install_fakes(scout, monkeypatch, n_posts=2)
    scout.pipeline.run(handles=["getsmartcaffeine", "magicmind"], limit=2, n_ideas=2)
    httpd = scout.server.serve(port=0, open_browser=False, background=True)
    port = httpd.server_address[1]
    base = f"http://127.0.0.1:{port}"
    try:
        assert b"GSC Content Scout" in urllib.request.urlopen(base + "/").read()
        rep = json.load(urllib.request.urlopen(base + "/api/report"))
        vid = next(p for p in rep["posts"] if p["media"]["video"])["media"]["video"]
        req = urllib.request.Request(f"{base}/{vid}", headers={"Range": "bytes=0-99"})
        r = urllib.request.urlopen(req)
        assert r.status == 206 and len(r.read()) == 100
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/data/../scout/server.py")
    finally:
        httpd.shutdown()


def test_claude_sees_frames_slides_and_comments(scout, monkeypatch):
    install_fakes(scout, monkeypatch, n_posts=4)
    seen = {}
    orig = scout.analyze.call_json

    def spy(system, content, schema, **kw):
        if "gsc_fit" in schema["properties"]:
            labels = [b["text"] for b in content if b["type"] == "text" and b["text"].endswith(":")]
            prompt = content[-1]["text"]
            seen[prompt.split("POST: ")[1].split()[0]] = (labels, sum(b["type"] == "image" for b in content), prompt)
        return orig(system, content, schema, **kw)
    monkeypatch.setattr(scout.analyze, "call_json", spy)
    real_download = scout.fetch.download_media

    def with_comments(L, post, rec):
        rec["top_comments"] = [{"text": "need this before my 9am", "likes": 12}]
        return real_download(L, post, rec)
    monkeypatch.setattr(scout.fetch, "download_media", with_comments)
    scout.pipeline.run(handles=["magicmind"], limit=4, skip_ideas=True)

    reel = next(v for k, v in seen.items() if k.endswith("00"))
    labels, n_images, prompt = reel
    assert labels[0] == "Cover image:"
    frames = [l for l in labels if "VIDEO" in l]
    # The 3-second test video is watched start to finish: a frame every second.
    assert "3.0s long, shown start to finish" in frames[0]
    times = [l.split("t=")[1].split("s")[0] for l in frames]
    assert times[:3] == ["0.0", "1.0", "2.0"]
    assert 'said: "Okay so here\'s the thing"' in frames[0]        # speech lined up with the frame
    assert 'said: "nobody tells you about the 3pm slump"' in frames[1]
    assert "sound: (upbeat music)" in frames[2]
    assert n_images == len(labels)
    assert "need this before my 9am" in prompt
    carousel = next(v for k, v in seen.items() if k.endswith("02"))
    assert [l for l in carousel[0] if l.startswith("Slide")] == ["Slide 1:", "Slide 2:", "Slide 3:"]

    rep = json.loads(scout.paths.REPORT_JSON.read_text())
    mm = next(a for a in rep["accounts"] if a["handle"] == "magicmind")
    assert mm["coverage"]["videos"] == 2 and mm["coverage"]["watched"] == 2

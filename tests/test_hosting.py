"""Hosted mode: Apify fetching (with a stubbed Apify + CDN) and the team password."""
import base64
import importlib
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Shaped like apify/instagram-scraper output (resultsType "posts" / "details").
DETAILS = [{"username": "magicmind", "fullName": "Magic Mind", "biography": "World's first productivity drink",
            "followersCount": 250000, "followsCount": 300, "postsCount": 1200, "verified": True,
            "externalUrl": "https://magicmind.com", "businessCategoryName": "Brand", "private": False}]
POSTS = [
    {"id": "1", "type": "Video", "shortCode": "OLDPIN", "caption": "pinned", "likesCount": 900, "commentsCount": 20,
     "videoViewCount": 50000, "videoDuration": 21.5, "timestamp": "2025-01-01T10:00:00.000Z", "isPinned": True,
     "productType": "clips", "displayUrl": "https://cdn.test/a.jpg", "videoUrl": "https://cdn.test/a.mp4"},
    {"id": "2", "type": "Sidecar", "shortCode": "CAROU", "caption": "5 habits #focus", "hashtags": ["focus"],
     "likesCount": 300, "commentsCount": 12, "timestamp": "2026-11-20T10:00:00.000Z",
     "displayUrl": "https://cdn.test/b.jpg",
     "childPosts": [{"type": "Image", "displayUrl": "https://cdn.test/b0.jpg"},
                    {"type": "Video", "displayUrl": "https://cdn.test/b1.jpg", "videoUrl": "https://cdn.test/b1.mp4"}]},
    {"id": "3", "type": "Image", "shortCode": "PIC", "caption": "", "likesCount": -1, "commentsCount": 2,
     "timestamp": "2026-11-18T10:00:00.000Z", "displayUrl": "https://cdn.test/c.jpg", "alt": "A can on a desk"},
    {"id": "4", "type": "Video", "shortCode": "REEL", "caption": "POV: 3pm", "likesCount": 1200, "commentsCount": 40,
     "videoViewCount": 90000, "videoPlayCount": 120000, "timestamp": "2026-11-22T10:00:00.000Z",
     "productType": "clips", "displayUrl": "https://cdn.test/d.jpg", "videoUrl": "https://cdn.test/d.mp4"},
]


class Resp:
    def __init__(self, status, body=None, content=b""):
        self.status_code, self._body, self.content, self.text = status, body, content, json.dumps(body)

    def json(self):
        return self._body

    def iter_content(self, n):
        yield self.content


@pytest.fixture()
def apify(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("APIFY_TOKEN", "tok")
    import scout.paths
    importlib.reload(scout.paths)
    import scout.fetch, scout.fetch_apify
    importlib.reload(scout.fetch)
    importlib.reload(scout.fetch_apify)
    calls = []

    def fake_post(self, url, params=None, json=None, timeout=None):
        calls.append((url, json, self.headers.get("Authorization")))
        if json["resultsType"] == "details":
            return Resp(200, DETAILS if "magicmind" in json["directUrls"][0] else
                        [{"error": "not_found", "errorDescription": "Profile does not exist"}])
        return Resp(200, POSTS)

    monkeypatch.setattr("requests.Session.post", fake_post)
    monkeypatch.setattr("requests.get", lambda url, headers=None, timeout=None, stream=False: Resp(200, content=b"x" * 10))
    return scout, calls


def test_apify_backend_maps_posts(apify):
    scout, calls = apify
    assert scout.fetch.backend_name() == "apify"
    F = scout.fetch.backend()
    s, mode = F.make_loader()
    profile, info = F.fetch_profile(s, "magicmind")
    assert info["followers"] == 250000 and info["is_verified"]
    posts = F.latest_posts(profile, 3)
    assert [p["shortCode"] for p in posts] == ["REEL", "CAROU", "PIC"]  # old pinned post dropped
    recs = [F.post_record(p, "magicmind") for p in posts]
    reel, carou, pic = recs
    assert reel["kind"] == "reel" and reel["is_video"] and reel["views"] == 90000
    assert carou["kind"] == "carousel" and carou["hashtags"] == ["focus"]
    assert pic["kind"] == "image" and pic["likes"] == 0 and pic["alt_text"] == "A can on a desk"
    for p, r in zip(posts, recs):
        F.download_media(s, p, r)
    assert reel["media"]["video"].endswith("REEL.mp4")
    assert [x["type"] for x in carou["media"]["slides"]] == ["image", "video"]
    assert carou["media"]["video"].endswith("CAROU_1.mp4")
    assert calls[0][2] == "Bearer tok"
    assert calls[1][1]["resultsLimit"] == 6  # 3 + room for pinned posts


def test_apify_errors_are_readable(apify):
    scout, _ = apify
    F = scout.fetch.backend()
    s, _ = F.make_loader()
    with pytest.raises(scout.fetch.FetchError, match="does not exist"):
        F.fetch_profile(s, "nosuchbrand")


def test_team_password(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TEAM_PASSWORD", "brew-it")
    import scout.paths, scout.server
    importlib.reload(scout.paths)
    importlib.reload(scout.server)
    httpd = scout.server.serve(port=0, open_browser=False, background=True, host="127.0.0.1")
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        assert urllib.request.urlopen(base + "/healthz").read() == b"ok"
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/")
        assert e.value.code == 401
        bad = urllib.request.Request(base + "/", headers={"Authorization": "Basic " + base64.b64encode(b"x:nope").decode()})
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(bad)
        good = urllib.request.Request(base + "/api/status", headers={"Authorization": "Basic " + base64.b64encode(b"team:brew-it").decode()})
        st = json.load(urllib.request.urlopen(good))
        assert st["hosted"] is True and st["running"] is False
    finally:
        httpd.shutdown()

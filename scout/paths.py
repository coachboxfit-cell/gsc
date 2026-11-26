import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("SCOUT_DATA_DIR", ROOT / "data"))
DASHBOARD = ROOT / "dashboard"

POSTS = DATA / "posts"          # data/posts/<handle>/<shortcode>.json
MEDIA = DATA / "media"          # data/media/<handle>/<shortcode>[_N].mp4|jpg
PROFILES = DATA / "profiles"    # data/profiles/<handle>.json
SUMMARIES = DATA / "summaries"  # data/summaries/<handle>.json
PROGRESS = DATA / "progress.json"
REPORT_JSON = DATA / "report.json"
REPORT_JS = DATA / "report.js"
IDEAS = DATA / "ideas.json"
EXTRA_IDEAS = DATA / "ideas_extra.json"
BRAND_NOTES = ROOT / "brand_notes.md"


def ensure_dirs():
    for p in (DATA, POSTS, MEDIA, PROFILES, SUMMARIES):
        p.mkdir(parents=True, exist_ok=True)


def post_path(handle, shortcode):
    return POSTS / handle / f"{shortcode}.json"


def media_dir(handle):
    d = MEDIA / handle
    d.mkdir(parents=True, exist_ok=True)
    return d


def media_url(path):
    """Path under DATA -> URL the dashboard can load (relative to the site root)."""
    return "data/" + Path(path).resolve().relative_to(DATA.resolve()).as_posix()

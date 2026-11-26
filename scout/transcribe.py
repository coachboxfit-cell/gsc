"""Step 2: transcribe what is said in each video with ElevenLabs Scribe."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import requests

STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"


class TranscribeError(Exception):
    pass


def enabled():
    return bool(os.environ.get("ELEVENLABS_API_KEY"))


def _has_audio(video):
    if not shutil.which("ffprobe"):
        return True
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
         "-of", "csv=p=0", str(video)],
        capture_output=True, text=True,
    )
    return bool(out.stdout.strip())


def _to_audio(video, tmpdir):
    """Strip the video down to a small mono MP3 so uploads are fast."""
    if not shutil.which("ffmpeg"):
        return Path(video)
    out = Path(tmpdir) / (Path(video).stem + ".mp3")
    r = subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1",
         "-ar", "16000", "-b:a", "48k", str(out)],
        capture_output=True, text=True,
    )
    return out if r.returncode == 0 and out.exists() else Path(video)


def transcribe_file(video, session=None):
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise TranscribeError("ELEVENLABS_API_KEY is not set")
    if not _has_audio(video):
        return {"text": "", "language": None, "audio_events": [], "note": "no audio track"}
    session = session or requests.Session()
    with tempfile.TemporaryDirectory() as tmp:
        audio = _to_audio(video, tmp)
        with open(audio, "rb") as fh:
            resp = session.post(
                STT_URL,
                headers={"xi-api-key": key},
                data={
                    "model_id": os.environ.get("ELEVENLABS_STT_MODEL", "scribe_v1"),
                    "tag_audio_events": "true",
                    "timestamps_granularity": "word",
                },
                files={"file": (audio.name, fh, "audio/mpeg" if audio.suffix == ".mp3" else "video/mp4")},
                timeout=300,
            )
    if resp.status_code != 200:
        raise TranscribeError(f"ElevenLabs {resp.status_code}: {resp.text[:300]}")
    body = resp.json()
    words = body.get("words") or []
    events = [w["text"] for w in words if w.get("type") == "audio_event"]
    # First ~3 seconds of speech = the hook, which matters most on Reels.
    hook_words = [w["text"] for w in words if w.get("type") == "word" and (w.get("start") or 0) <= 3.0]
    return {
        "segments": _phrases(words),
        "events": [{"t": w.get("start") or 0, "text": w["text"]} for w in words if w.get("type") == "audio_event"],
        "text": (body.get("text") or "").strip(),
        "language": body.get("language_code"),
        "audio_events": sorted(set(events)),
        "first_3s": " ".join(hook_words).strip(),
    }


def _phrases(words, gap=0.6, max_words=12):
    """Timed phrases, so speech can be lined up with the video frames."""
    out, cur = [], None
    for w in words:
        if w.get("type") != "word":
            continue
        start, end = w.get("start") or 0, w.get("end") or w.get("start") or 0
        if cur and (start - cur["end"] > gap or cur["n"] >= max_words):
            out.append({k: cur[k] for k in ("start", "end", "text")})
            cur = None
        if not cur:
            cur = {"start": start, "end": end, "text": w["text"], "n": 1}
        else:
            cur["end"] = end
            cur["text"] += " " + w["text"]
            cur["n"] += 1
    if cur:
        out.append({k: cur[k] for k in ("start", "end", "text")})
    return out


def transcribe_post(video_files):
    """Transcribe every video in a post; carousel videos are joined in order."""
    parts, langs, events, first, per_video = [], set(), set(), None, []
    for i, v in enumerate(video_files):
        t = transcribe_file(v)
        per_video.append({"segments": t.get("segments") or [], "events": t.get("events") or []})
        if t.get("text"):
            parts.append(t["text"] if len(video_files) == 1 else f"[slide video {i + 1}] {t['text']}")
        if t.get("language"):
            langs.add(t["language"])
        events.update(t.get("audio_events") or [])
        if first is None and t.get("first_3s"):
            first = t["first_3s"]
    return {
        "text": "\n".join(parts),
        "languages": sorted(langs),
        "audio_events": sorted(events),
        "first_3s": first or "",
        "videos": per_video,
        "source": "elevenlabs",
    }

"""Live progress feed.

The pipeline writes data/progress.json after every step; the dashboard polls it
so you can watch Scout work through each account, post by post.
"""
import json
import threading
import time

from . import paths

_lock = threading.Lock()
MAX_EVENTS = 300


class Progress:
    """Thread-safe: several posts are transcribed/analysed at the same time."""

    def __init__(self, accounts, limit):
        self._mx = threading.RLock()
        self.state = {
            "status": "running",
            "started_at": time.time(),
            "updated_at": time.time(),
            "limit": limit,
            "stage": "starting",
            "current": None,
            "accounts": {
                a["handle"]: {"state": "queued", "done": 0, "total": limit, "error": None}
                for a in accounts
            },
            "events": [],
        }
        self._seq = 0
        self.flush()

    # ---- mutation helpers -------------------------------------------------
    def event(self, kind, handle=None, shortcode=None, **data):
        with self._mx:
            self._event(kind, handle, shortcode, **data)

    def _event(self, kind, handle=None, shortcode=None, **data):
        self._seq += 1
        self.state["events"].append(
            {"seq": self._seq, "t": time.time(), "kind": kind, "handle": handle,
             "shortcode": shortcode, **data}
        )
        self.state["events"] = self.state["events"][-MAX_EVENTS:]
        self.flush()

    def stage(self, stage, handle=None, shortcode=None, detail=None):
        with self._mx:
            self._stage(stage, handle, shortcode, detail)

    def _stage(self, stage, handle=None, shortcode=None, detail=None):
        self.state["stage"] = stage
        self.state["current"] = {"handle": handle, "shortcode": shortcode, "detail": detail}
        self.flush()

    def account(self, handle, **fields):
        with self._mx:
            self._account(handle, **fields)

    def bump(self, handle):
        """One more post of this account finished."""
        with self._mx:
            a = self.state["accounts"][handle]
            a["done"] = a.get("done", 0) + 1
            self.flush()

    def _account(self, handle, **fields):
        self.state["accounts"].setdefault(handle, {"state": "queued", "done": 0, "total": 0, "error": None})
        self.state["accounts"][handle].update(fields)
        self.flush()

    def finish(self, status="done"):
        self.state["status"] = status
        self.state["current"] = None
        self.state["stage"] = status
        self.flush()

    def flush(self):
        with self._mx:
            self.state["updated_at"] = time.time()
            write_json_atomic(paths.PROGRESS, self.state)


def write_json_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with _lock:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        tmp.replace(path)


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default

"""Tiny local web server for the dashboard (with video seeking + a live API)."""
import base64
import hmac
import json
import mimetypes
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from . import paths
from .progress import read_json

_job = {"thread": None}
_ideas_lock = threading.Lock()


def scan_running():
    return bool(_job["thread"] and _job["thread"].is_alive())


def start_scan(handles=None):
    """Start a scan in the background. Returns False if one is already running."""
    from . import pipeline
    if scan_running():
        return False
    t = threading.Thread(target=pipeline.run, kwargs={"handles": handles}, daemon=True)
    _job["thread"] = t
    t.start()
    return True


def _password():
    return os.environ.get("TEAM_PASSWORD", "")


def _safe_join(base, rel):
    target = (base / rel).resolve()
    if base.resolve() not in target.parents and target != base.resolve():
        return None
    return target


class Handler(BaseHTTPRequestHandler):
    server_version = "GSCScout/1.0"

    def log_message(self, *args):  # keep the terminal clean for the pipeline output
        pass

    def _authorized(self):
        """Team password (HTTP Basic auth, any username) when TEAM_PASSWORD is set."""
        pw = _password()
        if not pw:
            return True
        header = self.headers.get("Authorization", "")
        if header.startswith("Basic "):
            try:
                _, _, given = base64.b64decode(header[6:]).decode("utf-8").partition(":")
            except Exception:
                given = ""
            if hmac.compare_digest(given.encode(), pw.encode()):
                return True
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="GSC Content Scout", charset="UTF-8"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    # ------------------------------------------------------------------ GET
    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/healthz":
            return self._send(200, b"ok", "text/plain")
        if not self._authorized():
            return
        if path == "/api/progress":
            return self._json(read_json(paths.PROGRESS, {"status": "idle"}))
        if path == "/api/report":
            return self._json(read_json(paths.REPORT_JSON, None))
        if path == "/api/status":
            from . import fetch
            prog = read_json(paths.PROGRESS, {}) or {}
            return self._json({"running": scan_running(),
                               "hosted": bool(_password()) or os.environ.get("SCOUT_HOSTED") == "1",
                               "fetcher": fetch.backend_name(),
                               "last_scan": prog.get("started_at"),
                               "schedule_days": float(os.environ.get("SCAN_EVERY_DAYS") or 0),
                               "keys": {"elevenlabs": bool(os.environ.get("ELEVENLABS_API_KEY")),
                                        "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")),
                                        "apify": bool(os.environ.get("APIFY_TOKEN"))}})
        if path.startswith("/data/"):
            f = _safe_join(paths.DATA, path[len("/data/"):])
        else:
            f = _safe_join(paths.DASHBOARD, (path.lstrip("/") or "index.html"))
        if not f or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        return self._file(f)

    # ------------------------------------------------------------------ POST
    def do_POST(self):
        if not self._authorized():
            return
        path = urlparse(self.path).path
        length = min(int(self.headers.get("Content-Length") or 0), 100_000)
        try:
            body = json.loads(self.rfile.read(length) or b"{}") if length else {}
        except json.JSONDecodeError:
            body = {}
        if path == "/api/ideas":
            from . import pipeline, analyze
            brief = (body.get("brief") or "").strip()[:500]
            n = max(1, min(int(body.get("n") or 5), 10))
            if not analyze.enabled():
                return self._json({"error": "ANTHROPIC_API_KEY is not set"}, 400)
            if not _ideas_lock.acquire(blocking=False):
                return self._json({"error": "a teammate is brewing ideas right now, try again in a minute"}, 409)
            try:
                return self._json(pipeline.more_ideas(brief or None, n=n))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
            finally:
                _ideas_lock.release()
        if path == "/api/run":
            from . import accounts
            handles = [h for h in (body.get("handles") or []) if accounts.by_handle(h)] or None
            if not start_scan(handles):
                return self._json({"error": "a scan is already running"}, 409)
            return self._json({"started": True})
        return self._send(404, b"not found", "text/plain")

    # ------------------------------------------------------------------ helpers
    def _json(self, data, code=200):
        self._send(code, json.dumps(data, default=str).encode(), "application/json")

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, f):
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        size = f.stat().st_size
        rng = self.headers.get("Range")
        try:
            with open(f, "rb") as fh:
                if rng and rng.startswith("bytes="):
                    start_s, _, end_s = rng[6:].partition("-")
                    start = int(start_s) if start_s else 0
                    end = min(int(end_s) if end_s else size - 1, size - 1)
                    fh.seek(start)
                    chunk = fh.read(end - start + 1)
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                    self.send_header("Content-Length", str(len(chunk)))
                else:
                    chunk = fh.read()
                    self.send_response(200)
                    self.send_header("Content-Length", str(size))
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass


def scheduler(every_days):
    """Re-scan automatically every N days (hosted mode). Checks hourly."""
    def loop():
        while True:
            prog = read_json(paths.PROGRESS, {}) or {}
            last = prog.get("started_at") or 0
            interrupted = prog.get("status") == "running"  # server restarted mid-scan
            if not scan_running() and (interrupted or time.time() - last > every_days * 86400):
                print("Resuming interrupted scan" if interrupted else "Scheduled scan starting")
                start_scan()
            time.sleep(3600)
    threading.Thread(target=loop, daemon=True).start()


def serve(port=8765, open_browser=True, background=False, host="127.0.0.1"):
    paths.ensure_dirs()
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{httpd.server_address[1]}/"
    print(f"Dashboard: {url}" + ("  (team password on)" if _password() else ""))
    every = float(os.environ.get("SCAN_EVERY_DAYS") or 0)
    if every > 0 and not background:
        scheduler(every)
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    if background:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        return httpd
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass

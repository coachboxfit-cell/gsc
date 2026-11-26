"""Tiny local web server for the dashboard (with video seeking + a live API)."""
import json
import mimetypes
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from . import paths
from .progress import read_json

_job = {"thread": None}


def _safe_join(base, rel):
    target = (base / rel).resolve()
    if base.resolve() not in target.parents and target != base.resolve():
        return None
    return target


class Handler(BaseHTTPRequestHandler):
    server_version = "GSCScout/1.0"

    def log_message(self, *args):  # keep the terminal clean for the pipeline output
        pass

    # ------------------------------------------------------------------ GET
    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/api/progress":
            return self._json(read_json(paths.PROGRESS, {"status": "idle"}))
        if path == "/api/report":
            return self._json(read_json(paths.REPORT_JSON, None))
        if path == "/api/status":
            running = bool(_job["thread"] and _job["thread"].is_alive())
            return self._json({"running": running,
                               "keys": {"elevenlabs": bool(os.environ.get("ELEVENLABS_API_KEY")),
                                        "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY"))}})
        if path.startswith("/data/"):
            f = _safe_join(paths.DATA, path[len("/data/"):])
        else:
            f = _safe_join(paths.DASHBOARD, (path.lstrip("/") or "index.html"))
        if not f or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        return self._file(f)

    # ------------------------------------------------------------------ POST
    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}") if length else {}
        if path == "/api/ideas":
            from . import pipeline, analyze
            brief = (body.get("brief") or "").strip()[:500]
            n = max(1, min(int(body.get("n") or 5), 10))
            if not analyze.enabled():
                return self._json({"error": "ANTHROPIC_API_KEY is not set"}, 400)
            try:
                return self._json(pipeline.more_ideas(brief or None, n=n))
            except Exception as e:
                return self._json({"error": str(e)}, 500)
        if path == "/api/run":
            if _job["thread"] and _job["thread"].is_alive():
                return self._json({"error": "a scan is already running"}, 409)
            from . import pipeline
            handles = body.get("handles") or None
            t = threading.Thread(target=pipeline.run, kwargs={"handles": handles}, daemon=True)
            _job["thread"] = t
            t.start()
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


def serve(port=8765, open_browser=True, background=False):
    paths.ensure_dirs()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"Dashboard: {url}")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    if background:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        return httpd
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass

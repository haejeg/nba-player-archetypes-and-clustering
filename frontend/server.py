"""Tiny local server for the presentation page (standard library only).

  python frontend/server.py            # then open http://localhost:8000
  python frontend/server.py --port 8080

Routes:
  /                                   index.html
  /build/...                          extracted chart images
  /api/nav                            chapters, analyses (with scope), teams, seasons
  /api/analysis?id=&season=&team=     one analysis's charts; runs the notebook on first request
"""
from __future__ import annotations

import argparse
import json
import threading
import traceback
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import build
from config import FRONTEND

_build_lock = threading.Lock()  # one notebook run at a time


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(FRONTEND), **kw)

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        try:
            if url.path == "/api/nav":
                return self._json({**build.options(),
                                   "analyses": [a for a in build.analyses() if a["available"]]})
            if url.path == "/api/analysis":
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                opts = build.options()
                season = q.get("season") or build.DEFAULT_SEASON
                team = q.get("team") or None
                if season not in opts["seasons"] or (team and team not in {t["code"] for t in opts["teams"]}):
                    return self._json({"error": "unknown season or team"}, 400)
                a = build.get_analysis(q.get("id", ""))
                with _build_lock:
                    return self._json(build.run_analysis(a, season, team))
        except KeyError as e:
            return self._json({"error": str(e)}, 404)
        except Exception as e:  # surface build failures on the page instead of a blank screen
            traceback.print_exc()
            return self._json({"error": str(e)}, 500)
        if url.path.startswith("/build/_sandbox"):
            return self.send_error(404)
        return super().do_GET()

    def log_message(self, fmt, *args):
        if "/api/" in str(args[0] if args else ""):
            super().log_message(fmt, *args)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    port = ap.parse_args().port
    print(f"Serving on http://localhost:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()

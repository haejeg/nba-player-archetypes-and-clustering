"""Local server for the project site: JSON API + the static frontend (standard library + the model's pandas/sklearn).

  python backend/build.py --all-seasons   # once: run every notebook and save the charts (Presentation page)
  python backend/server.py                # then open http://localhost:8000
  python backend/server.py --port 8080
  python backend/server.py --live         # run notebooks on click instead (slow first view)

Static:
  /                                   frontend/index.html, css/, js/
  /build/...                          chart images extracted by build.py (backend/build/)

Players & Teams (model.py, computed in memory at startup):
  /api/meta                           archetypes, stat definitions, seasons, teams, model info
  /api/players?season=25-26|all&scope=season|all
                                      every player-season with value + rank inside its archetype
  /api/player?pid=jokicni01&season=22-23
                                      one player-season: percentiles, standout stats, comps, career
  /api/teams?season=25-26&basis=blend each team with its closest earlier team and closest earlier champion
  /api/team?team=DEN&season=25-26&basis=blend|mix|style&pool=all|past|winners|champions&other=0|1
                                      the team-seasons most like one team-season

Presentation (notebook charts, build.py):
  /api/nav                            chapters, analyses (with scope), teams, seasons
  /api/analysis?id=&season=&team=     one analysis's charts
"""
from __future__ import annotations

import argparse
import gzip
import json
import mimetypes
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import build
import model
from config import BUILD, FRONTEND

_build_lock = threading.Lock()  # one notebook run at a time
LIVE = False  # True: run notebooks on click when a result is missing or stale

BASES, POOLS = {"blend", "mix", "style"}, {"all", "past", "winners", "champions"}


class BadRequest(Exception):
    pass


def api_players(q):
    m = model.get()
    season = q.get("season", m.seasons[0])
    if season != "all" and season not in m.seasons:
        raise BadRequest("unknown season")
    scope = q.get("scope", "season" if season != "all" else "all")
    if scope not in ("season", "all"):
        raise BadRequest("scope must be season or all")
    return m.players(season, scope)


def api_team(q):
    basis, pool = q.get("basis", "blend"), q.get("pool", "all")
    if basis not in BASES or pool not in POOLS:
        raise BadRequest("unknown basis or pool")
    return model.get().team(q.get("team", ""), q.get("season", ""), basis, pool, q.get("other") == "1")


def api_teams(q):
    m, basis = model.get(), q.get("basis", "blend")
    season = q.get("season", m.seasons[0])
    if season not in m.seasons or basis not in BASES:
        raise BadRequest("unknown season or basis")
    return m.teams(season, basis)


def api_analysis(q):
    opts = build.options()
    season = q.get("season") or build.DEFAULT_SEASON
    team = q.get("team") or None
    if season not in opts["seasons"] or (team and team not in {t["code"] for t in opts["teams"]}):
        raise BadRequest("unknown season or team")
    a = build.get_analysis(q.get("id", ""))
    if LIVE:
        with _build_lock:
            return build.run_analysis(a, season, team)
    manifest = build.load_built(a, season, team)
    if manifest is None:
        cmd = f"python backend/build.py --only {a['id']}"
        if a["scope"] in ("season", "team"):
            cmd += f" --season {season}"
        if a["scope"] == "team":
            cmd += f" --team {team}"
        raise FileNotFoundError(f"Not built yet. Run: {cmd}  (or build.py --all-seasons)")
    return manifest


ROUTES = {
    "/api/meta": lambda q: model.get().meta(),
    "/api/players": api_players,
    "/api/player": lambda q: model.get().player(q.get("pid", ""), q.get("season", "")),
    "/api/teams": api_teams,
    "/api/team": api_team,
    "/api/nav": lambda q: {**build.options(), "analyses": [a for a in build.analyses() if a["available"]]},
    "/api/analysis": api_analysis,
}


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: bytes, ctype: str, status=200, cache="no-store"):
        if len(body) > 1024 and "gzip" in self.headers.get("Accept-Encoding", "") and \
                (ctype.startswith(("application/json", "text/", "application/javascript"))):
            body = gzip.compress(body, compresslevel=5)
            gz = True
        else:
            gz = False
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", cache)
        if gz:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status=200):
        self._send(json.dumps(obj, separators=(",", ":")).encode(), "application/json", status)

    def _static(self, root: Path, rel: str):
        path = (root / rel).resolve()
        if root.resolve() not in path.parents and path != root.resolve() or not path.is_file():
            return self._send(b"not found", "text/plain", 404)
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype in ("text/javascript",):
            ctype = "application/javascript"
        if ctype.startswith("text/") or ctype == "application/javascript":
            ctype += "; charset=utf-8"
        self._send(path.read_bytes(), ctype, cache="no-cache")

    def do_GET(self):
        url = urlparse(self.path)
        path = unquote(url.path)
        if path in ROUTES:
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            t0 = time.time()
            try:
                return self._json(ROUTES[path](q))
            except BadRequest as e:
                return self._json({"error": str(e)}, 400)
            except FileNotFoundError as e:
                return self._json({"error": str(e)}, 404)
            except KeyError as e:
                return self._json({"error": str(e).strip("'\"")}, 404)
            except Exception as e:  # surface failures on the page instead of a blank screen
                traceback.print_exc()
                return self._json({"error": str(e)}, 500)
            finally:
                if time.time() - t0 > 1:
                    print(f"  {path} took {time.time() - t0:.1f}s")
        if path.startswith("/build/"):
            if path.startswith("/build/_sandbox"):
                return self._send(b"not found", "text/plain", 404)
            return self._static(BUILD, path[len("/build/"):])
        return self._static(FRONTEND, path.lstrip("/") or "index.html")

    def log_message(self, fmt, *args):
        if args and str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            super().log_message(fmt, *args)


def main():
    global LIVE
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--live", action="store_true",
                    help="run notebooks on click instead of only loading results saved by build.py")
    args = ap.parse_args()
    LIVE = args.live

    print("Fitting archetype model (kmeans across seasons) ...", flush=True)
    m = model.get()
    info = m.meta()["model"]
    agree = info["notebook_agreement"]
    print(f"  {info['player_seasons']} player-seasons, {info['team_seasons']} team-seasons, k={info['k']}, "
          f"{m.built_seconds}s" + (f", {agree:.1%} label agreement with the notebook's player_archetypes.csv"
                                   if agree is not None else ""))
    print(f"Serving on http://localhost:{args.port}  "
          f"({'live: runs notebooks on click' if LIVE else 'presentation loads saved charts only'}; Ctrl+C to stop)")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()

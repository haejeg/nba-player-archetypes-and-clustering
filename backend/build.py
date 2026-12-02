"""Run the team's analysis notebooks headlessly and extract their charts for the frontend.

Analyses are .ipynb notebooks or plain .py scripts split into "# %% Title" cells (each
"# %% Title" becomes a "## Title" heading, like a notebook section).

The original notebooks and data/ are never modified:
  * data/ and notebooks/ are mirrored into backend/build/_sandbox and executed there,
    so any CSV a notebook writes (e.g. pca_scores.csv) lands in the sandbox.
  * SEASON / TEAM are injected into an in-memory copy of a notebook, and only if that
    notebook already defines them itself (see README.md). The injected cell goes right
    after the notebook's own `SEASON = ...` line so it overrides the defaults.

Each notebook's scope decides how often it runs (and what pickers the page shows):
  fixed/all -> once            build/_static/<id>/
  season    -> once per season build/<season>/_league/<id>/
  team      -> per team-season build/<season>/<team>/<id>/

Usage:
  python backend/build.py                          # every analysis, default season (team-level: --team needed)
  python backend/build.py --season 18-19 --team DEN
  python backend/build.py --all-seasons            # all season-level analyses for every season
  python backend/build.py --all-seasons --all-teams # everything (slow)
"""
from __future__ import annotations

import argparse
import base64
import csv
import json
import re
import shutil
import sys
import time
from pathlib import Path

import nbformat
from nbclient import NotebookClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (BUILD, CHAPTERS, DEFAULT_SEASON, REPO, SANDBOX, TEAM_ALIASES,  # noqa: E402
                    TEAM_MINUTES_CSV, TEAM_NAMES)

BUILD_VERSION = 4  # bump when the manifest format changes, to invalidate old caches
SEASON_ASSIGN = re.compile(r"^\s*SEASON\s*=", re.M)
TEAM_ASSIGN = re.compile(r"^\s*TEAM\s*=", re.M)
PY_CELL = re.compile(r"^# %%(.*)$", re.M)
TITLE_CALL = re.compile(r"(?:set_title|plt\.title|suptitle)\(\s*(f?)(['\"])(.+?)\2")


# ---------- catalogue --------------------------------------------------------

def load_source(path: Path):
    """A notebook, or a .py script whose "# %% Title" markers become cells + "## Title" headings."""
    if path.suffix != ".py":
        return nbformat.read(path, as_version=4)
    text = path.read_text()
    marks = list(PY_CELL.finditer(text))
    cells = []
    for i, m in enumerate(marks):
        body = text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)].strip("\n")
        if m.group(1).strip():
            cells.append(nbformat.v4.new_markdown_cell("## " + m.group(1).strip()))
        if body.strip():
            cells.append(nbformat.v4.new_code_cell(body))
    if not marks:
        cells.append(nbformat.v4.new_code_cell(text))
    # some scripts call plt.show() in a module; the inline backend still captures those figures
    return nbformat.v4.new_notebook(cells=cells)


def detect_scope(nb) -> str:
    code = [c.source for c in nb.cells if c.cell_type == "code"]
    has_season = any(SEASON_ASSIGN.search(s) for s in code)
    has_team = any(TEAM_ASSIGN.search(s) for s in code)
    return "team" if has_season and has_team else "season" if has_season else "fixed"


def analyses() -> list[dict]:
    """Flattened, ordered list of analyses with id, chapter, scope and availability."""
    out = []
    for chapter, entries in CHAPTERS:
        for e in entries:
            path = REPO / e["notebook"]
            available = path.exists()
            scope = e.get("scope") or (detect_scope(load_source(path)) if available else None)
            out.append({**e, "id": e.get("id") or Path(e["notebook"]).stem, "chapter": chapter,
                        "scope": scope, "available": available})
    return out


def get_analysis(aid: str) -> dict:
    for a in analyses():
        if a["id"] == aid and a["available"]:
            return a
    raise KeyError(f"unknown analysis {aid!r}")


def options() -> dict:
    """Teams and seasons available in the merged multi-season data."""
    seasons, teams = set(), set()
    with open(TEAM_MINUTES_CSV, newline="") as f:
        for r in csv.DictReader(f):
            seasons.add(r["Season"])
            t = TEAM_ALIASES.get(r["Team"], r["Team"])
            if t in TEAM_NAMES:
                teams.add(t)
    return {
        "seasons": sorted(seasons, reverse=True),
        "default_season": DEFAULT_SEASON,
        "teams": [{"code": t, "name": TEAM_NAMES[t]} for t in sorted(teams, key=TEAM_NAMES.get)],
    }


# ---------- helpers ----------------------------------------------------------

def newest_mtime(*paths: Path) -> float:
    m = 0.0
    for p in paths:
        if p.is_file():
            m = max(m, p.stat().st_mtime)
        elif p.is_dir():
            for f in p.rglob("*"):
                if f.is_file():
                    m = max(m, f.stat().st_mtime)
    return m


def sync_sandbox() -> None:
    """Mirror data/, notebooks/ and backend/analyses/ into the sandbox (copy only files that changed)."""
    for top in ("data", "notebooks", "backend/analyses"):
        src_root, dst_root = REPO / top, SANDBOX / top
        for src in src_root.rglob("*"):
            if not src.is_file() or ".ipynb_checkpoints" in src.parts:
                continue
            dst = dst_root / src.relative_to(src_root)
            if not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)


def data_team_code(team: str, season: str) -> str:
    """Picker code -> the code the data uses that season (Charlotte was CHA before 14-15)."""
    if team != "CHO":
        return team
    with open(TEAM_MINUTES_CSV, newline="") as f:
        codes = {r["Team"] for r in csv.DictReader(f) if r["Season"] == season}
    return "CHA" if "CHA" in codes and "CHO" not in codes else "CHO"


def inject_params(nb, params: dict) -> None:
    """Insert a parameter cell right after the notebook's own SEASON assignment."""
    idx = next(i for i, c in enumerate(nb.cells)
               if c.cell_type == "code" and SEASON_ASSIGN.search(c.source))
    lines = ["# injected by backend/build.py (not part of the notebook on disk)"]
    lines += [f"{k} = {v!r}" for k, v in params.items()]
    nb.cells.insert(idx + 1, nbformat.v4.new_code_cell("\n".join(lines) + "\n"))


def captions_for(cell) -> list[str]:
    """Chart titles written literally in the cell; f-string titles keep their fixed parts."""
    out = []
    for is_f, _, text in TITLE_CALL.findall(cell.source):
        if is_f and "{" in text:
            text = re.sub(r"\{[^}]*\}", "…", text)
            if "…" in re.sub(r"\([^)]*\)", "", text):  # mostly placeholder -> not worth showing
                text = ""
        out.append(text.strip())
    return out


# ---------- core -------------------------------------------------------------

def cache_key(a: dict, season: str, team: str | None) -> tuple[str, dict]:
    if a["scope"] == "team":
        if not team:
            raise ValueError(f"{a['title']} needs a team")
        return f"{season}/{team}", {"SEASON": season, "TEAM": data_team_code(team, season)}
    if a["scope"] == "season":
        return f"{season}/_league", {"SEASON": season}
    return "_static", {}


def load_built(a: dict, season: str = DEFAULT_SEASON, team: str | None = None) -> dict | None:
    """The saved result of an earlier build, without running anything (None if never built)."""
    key, _ = cache_key(a, season, team)
    path = BUILD / key / a["id"] / "manifest.json"
    if not path.exists():
        return None
    manifest = json.loads(path.read_text())
    return manifest if manifest.get("version") == BUILD_VERSION else None


def run_analysis(a: dict, season: str = DEFAULT_SEASON, team: str | None = None, force: bool = False) -> dict:
    key, params = cache_key(a, season, team)
    src_nb = REPO / a["notebook"]
    out_dir = BUILD / key / a["id"]
    manifest_path = out_dir / "manifest.json"

    # run prerequisites first (e.g. PCA writes the scores K-Means reads); a rebuilt prerequisite
    # has a newer manifest, which invalidates this analysis's cache below
    need_manifests = []
    for nid in a.get("needs", []):
        n = get_analysis(nid)
        run_analysis(n, season, team, force=force)
        need_manifests.append(BUILD / cache_key(n, season, team)[0] / n["id"] / "manifest.json")
    # a script may import helpers from its folder or from notebooks/, so changes there invalidate the cache
    deps = (src_nb.parent, REPO / "notebooks") if src_nb.suffix == ".py" else (src_nb,)
    deps_mtime = newest_mtime(*deps, REPO / "data", *need_manifests)

    if manifest_path.exists() and not force:
        cached = json.loads(manifest_path.read_text())
        if cached.get("version") == BUILD_VERSION and cached.get("deps_mtime", 0) >= deps_mtime:
            return cached

    nb = load_source(src_nb)
    sync_sandbox()
    if params:
        inject_params(nb, params)

    run_dir = SANDBOX / Path(a["notebook"]).parent
    print(f"  running {a['notebook']} [{key}] ...", flush=True)
    t0 = time.time()
    NotebookClient(nb, timeout=900, kernel_name="python3", allow_errors=True,
                   resources={"metadata": {"path": str(run_dir)}}).execute()

    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "img").mkdir(parents=True)
    nbformat.write(nb, out_dir / "executed.ipynb")

    show_text, hidden = a.get("show_text", False), set(a.get("hide_sections", []))
    groups, errors, section, n = [], [], None, 0

    def add(item):
        if not groups or groups[-1]["heading"] != section:
            groups.append({"heading": section, "items": []})
        groups[-1]["items"].append(item)

    for i, cell in enumerate(nb.cells):
        if cell.cell_type == "markdown":
            # "## Section" headings become h2s; a lone "# Notebook title" would just repeat the h1
            heads = [l.lstrip("#").strip() for l in cell.source.splitlines() if l.startswith("##")]
            if heads:
                section = heads[0]
            continue
        if cell.cell_type != "code":
            continue
        titles, k = captions_for(cell), 0
        for o in cell.get("outputs", []):
            if o.get("output_type") == "error":
                errors.append({"cell": i, "error": f"{o.get('ename')}: {o.get('evalue')}"[:300]})
            if section in hidden:
                continue
            if show_text and o.get("output_type") == "stream" and o.get("name") == "stdout":
                text = o["text"] if isinstance(o["text"], str) else "".join(o["text"])
                if text.strip():
                    add({"type": "text", "text": text.strip("\n"), "cell": i})
                continue
            png = o.get("data", {}).get("image/png") if "data" in o else None
            if not png:
                continue
            n += 1
            name = f"img/{n:02d}.png"
            (out_dir / name).write_bytes(base64.b64decode(png))
            add({"type": "img", "src": f"/build/{key}/{a['id']}/{name}",
                 "caption": titles[k] if k < len(titles) else "", "cell": i})
            k += 1

    manifest = {
        "version": BUILD_VERSION,
        **{k: a[k] for k in ("id", "chapter", "title", "notebook", "scope")},
        "season": season if a["scope"] in ("season", "team") else None,
        "team": team if a["scope"] == "team" else None,
        "team_name": TEAM_NAMES.get(team) if a["scope"] == "team" else None,
        "groups": groups,
        "errors": errors,
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seconds": round(time.time() - t0, 1),
        "deps_mtime": deps_mtime,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2))
    print(f"    {n} charts, {len(errors)} errors, {manifest['seconds']}s", flush=True)
    return manifest


# ---------- CLI --------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--season", default=DEFAULT_SEASON, help="e.g. 18-19 (default %(default)s)")
    ap.add_argument("--team", default=None, help="e.g. DEN (used by team-level analyses)")
    ap.add_argument("--all-seasons", action="store_true")
    ap.add_argument("--all-teams", action="store_true")
    ap.add_argument("--only", default=None, help="analysis id, e.g. kmeans")
    ap.add_argument("--force", action="store_true", help="ignore cache")
    a = ap.parse_args()

    opts = options()
    seasons = opts["seasons"] if a.all_seasons else [a.season]
    teams = [t["code"] for t in opts["teams"]] if a.all_teams else ([a.team] if a.team else [])

    for an in analyses():
        if not an["available"] or (a.only and an["id"] != a.only):
            continue
        if an["scope"] in ("fixed", "all"):
            run_analysis(an, force=a.force)
        elif an["scope"] == "season":
            for s in seasons:
                run_analysis(an, s, force=a.force)
        elif not teams:
            print(f"  skipping {an['id']} (team-level; pass --team or --all-teams)")
        else:
            for s in seasons:
                for t in teams:
                    run_analysis(an, s, t, force=a.force)


if __name__ == "__main__":
    main()

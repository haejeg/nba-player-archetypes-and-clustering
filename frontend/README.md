# Presentation frontend

A minimal local web page that shows the charts from the project notebooks, organized for the presentation:

- **Sidebar:** chapters in talk order (1 · The Data, 2 · Archetypes, 3 · Team Builds, 4 · Anomalies, 5 · Extras). **← / →** steps through analyses like slides.
- **h1:** the analysis (e.g. *K-Means*). **h2:** the notebook's own `##` section headings, each followed by its charts.
- **Pickers appear only when the analysis uses them.** A season-level analysis shows *Season*, and a team-level one shows *Team + Season*. The chosen season and team stay selected as you move between analyses.

> This `frontend/` folder was written entirely by Claude Code. It does not modify any notebook or anything under `data/`.

## Run it

```bash
source .venv/bin/activate
pip install nbclient nbformat        # one-time
python frontend/server.py            # open http://localhost:8000
```

The URL keeps your place (`#/kmeans?season=18-19&team=DEN`), so you can bookmark a starting slide.

## How each analysis's scope is decided

The scope is detected from the notebook itself, so nothing needs to be configured:

| Notebook defines… | Scope | Pickers | Runs |
|---|---|---|---|
| neither `SEASON` nor `TEAM` | fixed | none | once |
| `SEASON = '25-26'` | season | Season | once per season (13 total) |
| `SEASON = '25-26'` **and** `TEAM = None` | team | Team + Season | once per team-season |

A notebook that covers every season at once can set `"scope": "all"` in `config.py`. It then shows an "All seasons" badge and no pickers.

When the page runs a notebook, it inserts a cell directly below the notebook's own `SEASON =` line that sets the chosen values. This happens in an in-memory copy only; the file on disk is never changed. `TEAM` is a Basketball-Reference code such as `'DEN'`. Charlotte is passed as `CHA` or `CHO`, whichever that season's data uses.

### Guidance for converting notebooks (for the team)
- **Season-level** (PCA, k-means, decision tree, EDA, shooting): load `data/processed/multi-season/player_seasons_500mp.csv` and filter with `df['Season'] == SEASON`. Write intermediate files to season-specific names, e.g. `pca_scores_{SEASON}.csv`.
- **Team-level** (archetype mix, team gaps): fit or label on the whole league for that season, then select `TEAM`'s players. Traded players are `advanced_Team == '2TM'/'3TM'`; `multi-season/player_team_minutes.csv` lists the teams they actually played for.
- **Chapter 3 is already wired up.** `config.py` expects `notebooks/team-builds/archetype_mix.ipynb` and `notebooks/team-builds/team_gaps.ipynb`. Notebooks that don't exist yet are hidden, and each one appears in the sidebar as soon as its file is created.

To rename, reorder or add analyses, edit `CHAPTERS` in `config.py`.

### Python scripts as analyses
An analysis can also be a `.py` script split into `# %% Title` cells, like `notebooks/anomly-detection/present_results.py`. Each `# %% Title` becomes a `##` section. That script has no `SEASON =` line; it takes `--season` on the command line. So its `config.py` entry sets `"scope": "season", "season_arg": "--season"`, and the page passes the picked season as that flag. With `"show_text": True`, printed output (the anomaly tables and explanations) is shown between the charts. `"hide_sections"` hides the output of setup and file-saving steps.

## How it works

1. `build.py` copies `data/` and `notebooks/` into `frontend/build/_sandbox/` and runs the notebooks **there** with `nbclient`. Anything a notebook writes stays in the sandbox.
2. Charts (`image/png` outputs) are extracted and grouped by the notebook's `##` headings into `frontend/build/<season>/<team or _league>/<id>/`, or `frontend/build/_static/<id>/` for fixed-scope notebooks.
3. `server.py` runs an analysis the first time it's requested and serves it from the cache after that. The cache is rebuilt automatically when the notebook or anything in `data/` changes.

`frontend/build/` is git-ignored.

## Before presenting

Pre-build so nothing has to run live:

```bash
python frontend/build.py                          # fixed + season-level for 2025-26
python frontend/build.py --all-seasons            # season-level for every season
python frontend/build.py --season 22-23 --team DEN  # team-level for one team-season
```

Other flags: `--all-teams`, `--only kmeans`, `--force` (ignore the cache).

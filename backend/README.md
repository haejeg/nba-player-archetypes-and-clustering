# Project site: backend + frontend

A local web app for the project, in two folders:

| Folder | What's in it |
|---|---|
| `backend/` | Python. `server.py` (JSON API + serves the frontend), `model.py` (archetypes & team similarity), `build.py` + `config.py` + `analyses/` (runs the notebooks for the Presentation page) |
| `frontend/` | Static files only: `index.html`, `css/app.css`, `js/` (`app.js` router, `players.js`, `teams.js`, `presentation.js`, `lib.js`). No build step. |

> Written by Claude Code. It never modifies a notebook or anything under `data/`.

## Run it

```bash
pip install -r backend/requirements.txt          # one-time (use the Python your notebooks run on)
python backend/server.py                          # open http://localhost:8000
python backend/build.py --all-seasons             # optional: pre-build the notebook charts for the Presentation page
```

The server fits the archetype model at startup (about 2 seconds). It then prints how closely the labels match the
notebook's saved `player_archetypes.csv`. That is currently low (~19%): the site uses K = 8 and the notebook still uses
K = 7. Set `K = 8` in the notebook and re-run it to bring them back in line.

## The three sections

### Players: `#/players`
Every player-season with 500+ minutes since 2013-14, labelled with its archetype from
`notebooks/archetypes/kmeans_across_seasons.ipynb`.

- **Filter** by season (or all seasons), team, archetype and name, or show only anomalies: player-seasons with an
  **Unusual** score of 93+ (`ANOMALY_UNUSUAL` in `model.py`). This replaced the consensus flag from
  `notebooks/anomly-detection`, which now only feeds the Presentation page's Anomalies chapter.
- **Every stat shows its rank among the same archetype** (`#3/50`), either within that season or across all seasons.
  This covers minutes, games, per-game box score, FG%, 3P% (50+ attempts), FT% (25+), TS%, USG%, PER, BPM and Win Shares.
- **Unusual (0–100)** is how far the player sits from the centre of their archetype, as a percentile of all that
  archetype's player-seasons. 100 is the most atypical.
- **Arch rank (0–100)** is overall standing among the same archetype: the average of the player's percentiles in PTS,
  REB, AST, STL, BLK, TOV (fewer is better), FG%, 3P%, FT%, TS%, USG%, PER, BPM and Win Shares, ranked again within the
  group. It follows the season / all-seasons scope (`STANDING_STATS` in `model.py`). Unusual is about style; Arch rank
  is about how good.
- **Click a player** for the detail drawer. It shows the unusualness meter, the next-closest archetype (with a hybrid
  flag), resemblance to every archetype, and percentile bars for each stat vs. archetype peers. ★ marks the stats furthest
  from a typical peer. It also lists the nearest-style comps from any season and the player's archetype career path.

### Teams: `#/teams`
Which past team-seasons a team most resembles.

- **Roster mix:** the share of team minutes and of team plays (minutes × USG%) used by each archetype.
- **Playing style:** the minutes-weighted average of the players' style profiles (the PCA space the clusters live in).
- **Both** (default): the average of the two, each normalized.
- **Similarity** is a percentile. 99 means the pair is more alike than 99% of all team-season pairs since 2013-14.
- **Match against** earlier seasons (default), any season, contenders (60%+ or champion) or champions, optionally other franchises only.
- **Side-by-side view:** minutes and plays per archetype, record, team BPM, #1 option's share of plays, rotation size and both rosters.
- **League table:** every team in the season with its closest earlier team and its closest earlier champion.
- **Arch rank (team):** the minutes-weighted average of the players' Arch rank (500+ minute players, vs their
  archetype that season), with the team's rank among that season's teams. Shown in the team card, the side-by-side
  view and the league table, which can be sorted by it (click the column header).

### Presentation: `#/present/<analysis>`
The notebooks' charts in talk order, as before (sidebar chapters, ← / → between analyses, Season/Team pickers when an
analysis uses them). *K-Means Across Seasons* has been added to chapter 2.

## API

| Route | Returns |
|---|---|
| `/api/meta` | archetypes (name, description, colour slot, signature stats), stat definitions, seasons, teams, model info |
| `/api/players?season=25-26\|all&scope=season\|all` | rows with values + within-archetype ranks, and group sizes |
| `/api/player?pid=jokicni01&season=22-23` | one player-season in detail (percentiles, z-scores, comps, career, resemblance) |
| `/api/teams?season=25-26&basis=blend` | every team that season + closest earlier team / champion |
| `/api/team?team=DEN&season=25-26&basis=blend\|mix\|style&pool=past\|all\|winners\|champions&other=1` | closest team-seasons |
| `/api/nav`, `/api/analysis?id=&season=&team=` | Presentation page (notebook charts) |

JSON responses are gzip-compressed.

## How the archetype model works (`model.py`)

It uses the same steps and parameters as `kmeans_across_seasons.ipynb` except K (8 here, 7 in the notebook):
37 style features → play-by-play totals per 36 → standardize **within each season** (era adjustment) → PCA (80% variance,
7 components) → K-Means (k = 8, `random_state=42`, `n_init=20`). If you change the notebook's features, `K` or
`START_SEASON`, change the constants at the top of `model.py` to match.

The notebook leaves clusters unnamed (`C0`–`C7`), so the model **names them from each cluster's average stats**. It
takes the clearest match first: highest usage + points + assists → *Primary Creators*; most rebounds with fewest threes
→ *Rim-running centers*; rebounds + usage → *Hub bigs*; the next most rebounds → *Stretch/role bigs*; assists →
*Pass-first guards*; points + usage → *Secondary Creators*; 3PAr over rebounds → *Floor spacers*; the rest (steals, low
usage) → *Defensive wings*. Names follow the stats, not the cluster numbers, so a
re-run that renumbers clusters keeps the right names. Edit `ARCHETYPES` in `model.py` to rename them or change the descriptions.

Archetype colours use a colour-blind-checked 8-colour categorical palette (separate light and dark steps), assigned in
a fixed order so each archetype always keeps its colour.

## Presentation page: how notebooks are built

`build.py` copies `data/` and `notebooks/` into `backend/build/_sandbox/` and runs each notebook there with `nbclient`,
so anything a notebook writes stays in the sandbox. It saves each analysis's charts under `backend/build/`, which is
git-ignored. The server only loads those saved results unless it's started with `--live`, and a missing result shows
the exact `build.py` command to run.

Scope is detected from the notebook:

| Notebook defines… | Scope | Pickers | Runs |
|---|---|---|---|
| neither `SEASON` nor `TEAM` | fixed | none | once |
| `SEASON = '25-26'` | season | Season | once per season |
| `SEASON = '25-26'` **and** `TEAM = None` | team | Team + Season | once per team-season |

Set `"scope": "all"` in `config.py` for a notebook that covers every season at once (like *K-Means Across Seasons*).
To rename, reorder or add analyses, edit `CHAPTERS` in `config.py`. Notebooks that don't exist yet stay hidden until
the file is created. If an analysis reads a file another one writes, list the writer under `"needs"`.
`.py` scripts split into `# %% Title` cells work too (see `analyses/anomalies.py`).

```bash
python backend/build.py                            # fixed + season-level for 2025-26
python backend/build.py --all-seasons              # season-level for every season
python backend/build.py --season 22-23 --team DEN  # team-level for one team-season
python backend/build.py --only kmeans_across_seasons --force
```

# NBA Player Archetypes & Clustering

CSCI 4502 Data Mining, Fall 2026: final project.


Traditional positions (PG, SG, SF, PF, C) no longer describe how NBA players actually play. We use 13 seasons of
player data (2013-14 to 2025-26) to find data-driven player archetypes with PCA and K-Means. We then use those
archetypes to describe teams, find unusual players, and ask which roster mixes win.

Final model: era-adjusted K-Means (K = 8) on PCA-reduced style features. It finds eight archetypes: Primary
Creators, Secondary Creators, Pass-first Guards, Floor Spacers, Defensive Wings, Hub Bigs, Rim-running Centers and
Stretch/Role Bigs.

---

## Repository layout

```
data/
  basketball-reference/   raw per-season CSVs (advanced, per-game, per-100, shooting, play-by-play), 13-14 → 25-26
  raw/nba-api/            Synergy play-type and shot data pulled with nba_api
  processed/              outputs of the notebooks (merged tables, PCA scores, archetype labels, anomalies)
notebooks/                all of the data mining work (see below)
backend/ frontend/        project website (see "Presentation")
presentation/             charts, graphics and screenshots used in the final presentation
research/, concepts/      background notes and method ideas
```

---

## Notebooks

Every notebook is committed **with its outputs**, so the results, charts and tables can be read without re-running
anything. To re-run, open the notebook from its own folder because the paths are relative (`../../data/...`).

```bash
pip install -r backend/requirements.txt jupyter nba_api
jupyter lab
```

The order below is the order the pipeline runs in. Each step reads the previous step's files in `data/processed/`.

### 1. Data preprocessing: `notebooks/data-preprocessing/`
| Notebook | What it does |
|---|---|
| `player_data_merge.ipynb` | Merges the five Basketball-Reference tables for every season into one row per player-season. Writes `player_data_merged.csv`, `player_seasons_500mp.csv` (500+ minutes, the cutoff used everywhere) and `player_team_minutes.csv` (for traded players). |
| `player_shooting.ipynb` | Cleans the shooting-by-distance table (drops the league-average row, fixes headers) → `processed/reg-szn/shooting.csv`. |
| `nba_api.ipynb` | Pulls Synergy offensive/defensive play types and shot data from the NBA stats API. Pulls month by month because the endpoint caps a response at about 100k rows. |
| `passing_data.ipynb` | Pulls passing and touch tracking data → `processed/reg-szn/passing.csv`. |

### 2. Exploratory data analysis: `notebooks/exploratory-data-analysis/`
| Notebook | What it does |
|---|---|
| `nba_player_archetypes_eda.ipynb` | Dataset overview, missing values, distributions and correlations: what separates playing styles. |
| `win_share_r2_analysis.ipynb` | R² of each per-game stat against Win Shares |
| `principal-component-analysis.ipynb` | PCA on the style features. Writes the `pca_scores_*.csv` that K-Means uses. |
| `initial_shooting_data_analysis.ipynb` | First clustering attempt, on shot distance profiles only, with the elbow method. |

### 3. Archetypes: `notebooks/archetypes/`
| Notebook | What it does |
|---|---|
| `kmeans_across_seasons.ipynb` | Profiles each cluster, tracks archetype shares over time, and compares champions' and contenders' roster mixes. Writes `player_archetypes.csv` and `team_standings.csv`. |
| `kmeans.ipynb` | Validates K = 8: elbow and silhouette across K, stability across random seeds using RAND index, and K = 6 vs. K = 8 (ARI). |
| `percentile-decision-tree.ipynb` | Supervised alternative: rule-based labels from stat percentiles, learned by a decision tree and checked on a test split. |
| `nba_api_kmeans.ipynb` | Clusters players by what they run on offense and who they guard on defense, then relates each team's play-type usage to wins. |

### 4. Anomaly detection: `notebooks/anomly-detection/`
They find players whose style is statistically unusual for their season.
`anomaly_pipeline.py` runs five methods (Isolation Forest, LOF, robust Mahalanobis distance, PCA reconstruction
error, GMM likelihood). A player-season is flagged when 3+ methods agree.

```bash
cd notebooks/anomly-detection
python present_results.py                  #--season 22-23 for another season
```

Results are saved in `data/processed/anomalies/`.

---

## Key results

- Archetype labels: `data/processed/multi-season/player_archetypes.csv` (every 500+ minute player-season, 13-14 to 25-26).
- Model diagnostics and cluster profiles: the saved outputs of `kmeans.ipynb` and `kmeans_across_seasons.ipynb`.
- Anomalies: `data/processed/anomalies/` (all seasons, consensus-only, repeat players, top 10).
- Presentation charts and screenshots: `presentation/`.

---

## Presentation: project website

*Folders: `backend/`, `frontend/`, `presentation/`*

A local website that presents the results. The Players page shows every player-season with its archetype, rank
among archetype peers and an "unusual" score. The Teams page finds the past team-seasons most similar to a given
team. The Presentation page shows the notebooks' charts in talk order. `presentation/` holds the exported charts,
graphics and screenshots used in the talk.

> **Use of generative AI:** generative AI tools were used liberally to build the following parts of the project:
> the backend, frontend and presentation graphics. 

### Running the site

Needs Python 3.10+. From the repository root:

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
python backend/server.py                              # then open http://localhost:8000
```

- The server fits the archetype model at startup, which takes about 20 seconds on the first launch.

See `backend/README.md` for how each page and the API work.

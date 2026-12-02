"""Sidebar chapters, the analyses inside them, and their order (top to bottom = talk order).

Each analysis's scope is detected from its notebook (see build.py):
  fixed  - defines neither SEASON nor TEAM        -> no pickers, run once
  season - defines `SEASON = ...`                 -> Season picker, run once per season
  team   - defines `SEASON = ...` and `TEAM = ...` -> Team + Season pickers
Set "scope": "all" for a notebook that covers every season at once (no pickers, run once).

"notebook" may also be a .py script split into "# %% Title" cells. Optional per-analysis keys:
  id            - URL id (default: the file name)
  needs         - ids of analyses to run first for the same season/team (their output files feed this one)
  show_text     - also show printed output (tables, explanations) between the charts
  hide_sections - section titles whose output is not shown (e.g. setup or file-saving steps)

Notebooks that don't exist yet are hidden from the sidebar, so planned analyses
(e.g. the Team Builds chapter) appear automatically once the file is created.
Order matters within a run: kmeans.ipynb reads the pca_scores.csv written by the PCA notebook.
"""
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BACKEND = REPO / "backend"
FRONTEND = REPO / "frontend"          # static files only (index.html, css/, js/)
BUILD = BACKEND / "build"             # executed notebooks + extracted charts (git-ignored)
SANDBOX = BUILD / "_sandbox"  # private copy of data/ + notebooks/ so runs never touch the real files

DEFAULT_SEASON = "25-26"

CHAPTERS = [
    ("1 · The Data", [
        {"title": "Exploratory Data Analysis", "notebook": "notebooks/exploratory-data-analysis/nba_player_archetypes_eda.ipynb"},
        {"title": "Win Share R²", "notebook": "notebooks/exploratory-data-analysis/win_share_r2_analysis.ipynb"},
    ]),
    ("2 · Archetypes", [
        {"title": "PCA", "notebook": "notebooks/exploratory-data-analysis/principal-component-analysis.ipynb"},
        {"title": "K-Means", "notebook": "notebooks/archetypes/kmeans.ipynb",
         "needs": ["principal-component-analysis"]},  # reads pca_scores_{SEASON}.csv
        # one clustering over every season (13-14 onward), era-adjusted; also drives the Players/Teams pages
        {"title": "K-Means Across Seasons", "notebook": "notebooks/archetypes/kmeans_across_seasons.ipynb",
         "scope": "all"},
        {"title": "Decision Tree", "notebook": "notebooks/archetypes/percentile-decision-tree.ipynb"},
        {"title": "Shooting Profiles", "notebook": "notebooks/exploratory-data-analysis/initial_shooting_data_analysis.ipynb"},
    ]),
    ("3 · Team Builds", [
        {"title": "Archetype Mix", "notebook": "notebooks/team-builds/archetype_mix.ipynb"},
        {"title": "Team Gaps", "notebook": "notebooks/team-builds/team_gaps.ipynb"},
    ]),
    ("4 · Anomalies", [
        # wraps notebooks/anomly-detection/anomaly_pipeline.py so the Season picker changes the results
        {"title": "Anomaly Detection", "notebook": "backend/analyses/anomalies.py",
         "show_text": True, "hide_sections": ["Setup", "Season", "Load"]},
    ]),
    ("5 · Extras", [
        {"title": "Play-Type (API)", "notebook": "notebooks/archetypes/nba_api_kmeans.ipynb"},
    ]),
]

# Basketball-Reference abbreviations -> display names. CHA/CHO are the same franchise.
TEAM_NAMES = {
    "ATL": "Atlanta Hawks", "BOS": "Boston Celtics", "BRK": "Brooklyn Nets",
    "CHO": "Charlotte Hornets", "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers",
    "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets", "DET": "Detroit Pistons",
    "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
    "LAC": "LA Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies",
    "MIA": "Miami Heat", "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves",
    "NOP": "New Orleans Pelicans", "NYK": "New York Knicks", "OKC": "Oklahoma City Thunder",
    "ORL": "Orlando Magic", "PHI": "Philadelphia 76ers", "PHO": "Phoenix Suns",
    "POR": "Portland Trail Blazers", "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs",
    "TOR": "Toronto Raptors", "UTA": "Utah Jazz", "WAS": "Washington Wizards",
}
TEAM_ALIASES = {"CHA": "CHO"}  # data code -> canonical picker code

TEAM_MINUTES_CSV = REPO / "data/processed/multi-season/player_team_minutes.csv"

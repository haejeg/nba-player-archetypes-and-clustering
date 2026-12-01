"""Anomaly detection, presented per season for the frontend.

Uses notebooks/anomly-detection/anomaly_pipeline.py unchanged. The first sections are for SEASON
(the page's Season picker); the rest cover all seasons and are the same on every season's page.
Runs from frontend/build/_sandbox/frontend/analyses/, a mirror of the repo, like the notebooks.
"""
# %% Setup
import sys
import pandas as pd

sys.path.insert(0, '../../notebooks/anomly-detection')
import anomaly_pipeline as ap

DATA_PATH = '../../data/processed/multi-season/player_seasons_500mp.csv'
pd.set_option('display.width', 250, 'display.max_colwidth', 110, 'display.max_rows', 200)

# %% Season
# kept alone in its cell: the frontend overrides SEASON in a cell inserted right after this one
SEASON = '25-26'

# %% Load
df, res = ap.run_all(DATA_PATH)
season = res[res['Season'] == SEASON].sort_values('mean_rank')

# %% Definition
print(f"""An anomaly is a player whose STYLE of play is statistically unusual compared with the other
players in the same season. It is not a data error and it is not "best player".

  1. 28 style features per player-season (per-100 rates, shot-location shares, usage, FT and
     3-point rates, per-36 turnover and foul types). No totals, no WS/BPM/PER. 500+ MP only.
  2. Standardize and run PCA separately for each season, so players are compared with their own league.
  3. Five methods score every player: Isolation Forest, Local Outlier Factor, robust Mahalanobis
     distance, PCA reconstruction error, GMM likelihood.
  4. A method flags a player in its top 5%. Consensus anomaly = flagged by at least {ap.MIN_VOTES} of 5.
  5. "Why" = the player's biggest gaps from the league median (robust z-scores).""")

# %% This season: most unusual players
print(f"20{SEASON}: {int(season['consensus'].sum())} consensus anomalies among {len(season)} players (500+ MP)\n"
      f"rank = average rank across the five methods; 1 = most unusual player of the season\n")
t = season.head(15)[['Player', 'Team', 'Pos', 'votes', 'mean_rank', 'consensus', 'why_unusual']].round(1)
t.index = range(1, len(t) + 1)
print(t.to_string())

# %% This season: cluster plot
ap.plot_season(res, SEASON)

# %% This season: how the methods ranked the top 3
for player in season['Player'].head(3):
    ap.explain(res, player, season=SEASON)

# %% All seasons: anomalies per season
print(ap.season_summary(res).to_string())
ap.plot_summary(res)

# %% All seasons: top 10 most extreme (one season per player)
top10 = ap.top_n(res, 10)
top10.index += 1
print(top10.to_string())

# %% All seasons: unusual in many seasons
rep = ap.repeat_table(res)
print(rep[rep['seasons_flagged'] >= 3][['Player', 'seasons_flagged', 'seasons_in_data', 'seasons']].to_string(index=False))
ap.plot_repeat_heatmap(res)

# %% All seasons: what makes players unusual
ap.plot_reasons(res)

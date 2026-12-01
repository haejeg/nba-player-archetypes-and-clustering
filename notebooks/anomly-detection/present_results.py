"""
Run this file and the anomaly results are presented, start to finish.

    python present_results.py                 # shows 2025-26 in the cluster plot
    python present_results.py --season 22-23  # pick another season for the cluster plot

Tables print in the terminal. Each chart opens in its own window: close the window to move on
to the next step. (In VS Code you can also run it cell by cell: each "# %%" is a step.)

Needs anomaly_pipeline.py in the same folder.
"""
# %% Setup
import sys, argparse
from pathlib import Path
import pandas as pd
import anomaly_pipeline as ap

try:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')    # accents (Dončić, İlyasova) on Windows
except Exception:
    pass

DATA_PATH = '../../data/processed/multi-season/player_seasons_500mp.csv'
OUT = Path('../../data/processed/anomalies')

parser = argparse.ArgumentParser()
parser.add_argument('--season', default='25-26', help="season for the cluster plot, e.g. 22-23")
args, _ = parser.parse_known_args()                                # ignores extra args from notebooks/IDEs

pd.set_option('display.width', 250, 'display.max_colwidth', 110, 'display.max_rows', 200)
line = '=' * 90

# %% Definition
print(f"""{line}
NBA PLAYER ANOMALIES, 2013-14 to 2025-26
{line}
An anomaly is a player whose STYLE of play is statistically unusual compared with the other
players in the same season. It is not a data error and it is not "best player".

How we found them (all from our Basketball-Reference data, 500+ MP):
  1. 28 style features per player-season (per-100 rates, shot-location shares, usage, FT and
     3-point rates, per-36 turnover and foul types). No totals, no WS/BPM/PER.
  2. Standardize and run PCA separately for each season, so players are compared with their own league.
  3. Five methods score every player: Isolation Forest, Local Outlier Factor, robust Mahalanobis
     distance, PCA reconstruction error, GMM likelihood.
  4. A method flags a player in its top 5%. Consensus anomaly = flagged by at least {ap.MIN_VOTES} of 5.
  5. "Why" = the player's biggest gaps from the league median (robust z-scores).
""")

# %% Run the pipeline
df, res = ap.run_all(DATA_PATH)
print(f"Scored {len(res):,} player-seasons -> {int(res['consensus'].sum())} consensus anomalies\n")

# %% 1. Overview by season
print(f"{line}\n1. CONSENSUS ANOMALIES BY SEASON\n{line}")
print(ap.season_summary(res).to_string(), '\n')
ap.plot_summary(res)

# %% 2. Top 10
print(f"{line}\n2. TOP 10 MOST EXTREME ANOMALIES (one season per player)\n"
      f"   rank = average rank across the five methods; 1 = most unusual of that season's players\n{line}")
top10 = ap.top_n(res, 10); top10.index += 1
print(top10.to_string(), '\n')

# %% 3. Cluster plot
print(f"{line}\n3. CLUSTER PLOT, {args.season}\n   each dot is a player (color = K-means cluster); circled red = consensus anomalies\n{line}")
ap.plot_season(res, args.season)

# %% 4. Explain the top three
print(f"{line}\n4. HOW THE METHODS RANKED THE TOP 3\n{line}")
for _, r in top10.head(3).iterrows():
    ap.explain(res, r['Player'], season=r['Season'])

# %% 5. Repeat anomalies
print(f"{line}\n5. UNUSUAL IN MANY SEASONS\n{line}")
rep = ap.repeat_table(res)
print(rep[rep['seasons_flagged'] >= 3][['Player', 'seasons_flagged', 'seasons_in_data', 'seasons']].to_string(index=False), '\n')
ap.plot_repeat_heatmap(res)

# %% 6. What makes players unusual
print(f"{line}\n6. WHAT MAKES PLAYERS UNUSUAL\n{line}")
ap.plot_reasons(res)

# %% Save
OUT.mkdir(parents=True, exist_ok=True)
keep = ['Season', 'player_id', 'Player', 'Team', 'Pos', 'Age', 'MP'] + ap.METHODS + ['votes', 'mean_rank', 'consensus', 'why_unusual']
res[keep].round(3).to_csv(OUT / 'anomalies_all_seasons.csv', index=False)
res[res['consensus']][keep].round(3).to_csv(OUT / 'anomalies_consensus_only.csv', index=False)
top10.to_csv(OUT / 'top10_unique_anomalies.csv', index_label='rank')
rep.to_csv(OUT / 'anomalies_repeat_players.csv', index=False)
print(f"{line}\nDone. Tables saved to {OUT.resolve()}\n{line}")
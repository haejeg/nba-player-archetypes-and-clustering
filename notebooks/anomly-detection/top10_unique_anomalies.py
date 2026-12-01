"""
Top 10 most extreme anomalies (one season per player).

Ranking: average rank across the five anomaly methods within a season (1 = most unusual of that
season's 500+ MP players). A player appears once, in the season where they were most extreme.

Needs anomaly_pipeline.py in the same folder.
"""
import pandas as pd
import matplotlib.pyplot as plt
import anomaly_pipeline as ap

# in our repo: '../../data/processed/multi-season/player_seasons_500mp.csv'
DATA_PATH = '/mnt/user-data/uploads/player_seasons_500mp.csv'

df, res = ap.run_all(DATA_PATH)

top = res.sort_values('mean_rank').drop_duplicates('player_id').head(10).copy()
cols = (['Player', 'Season', 'Team', 'Pos', 'votes', 'mean_rank'] +
        [m + '_rank' for m in ap.METHODS] + ['why_unusual'])
out = top[cols].round(1).reset_index(drop=True)
out.index += 1

pd.set_option('display.width', 250, 'display.max_colwidth', 100)
print(out.to_string())
out.to_csv('top10_unique_anomalies.csv', index_label='rank')

# one panel per player: their season's PCA plot with them highlighted
fig, axes = plt.subplots(2, 5, figsize=(22, 9))
for ax, (_, r) in zip(axes.ravel(), top.iterrows()):
    d = res[res['Season'] == r['Season']]
    ax.scatter(d['pc1'], d['pc2'], s=10, color='lightgray')
    ax.scatter(r['pc1'], r['pc2'], s=120, color='crimson', edgecolor='black', zorder=3)
    ax.set_title(f"{r['Player']} ({r['Season']})", fontsize=10)
    ax.set_xticks([]); ax.set_yticks([])
fig.suptitle('Top 10 anomalies: where each sits among their season (PC1 vs PC2)', fontsize=13)
plt.tight_layout(); plt.savefig('top10_unique_anomalies.png', dpi=130); plt.show()
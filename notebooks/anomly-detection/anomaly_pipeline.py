"""
NBA player-anomaly pipeline.

Finds players whose STYLE of play is statistically unusual compared with the rest of the same
season, using five independent methods, and provides helpers to display the results.

    import anomaly_pipeline as ap
    df, res = ap.run_all('player_seasons_500mp.csv')
    ap.top_n(res, 10)
    ap.plot_season(res, '22-23')
"""
import numpy as np, pandas as pd
import matplotlib.pyplot as plt, seaborn as sns
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
from sklearn.cluster import KMeans
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.covariance import MinCovDet
from sklearn.mixture import GaussianMixture

TOP_PCT, MIN_VOTES, SEED, N_CLUSTERS = 0.05, 3, 42, 8
METHODS = ['isolation_forest', 'lof', 'mahalanobis', 'recon_error', 'gmm_nll']

# friendly feature name -> column in player_seasons_500mp.csv   (28 style features, rates only)
FEATURES = {
    'FGA': 'per-100-possessions_FGA', '3PA': 'per-100-possessions_3PA', 'FTA': 'per-100-possessions_FTA',
    'PTS': 'per-100-possessions_PTS', 'TS%': 'advanced_TS%', '3PAr': 'advanced_3PAr', 'FTr': 'advanced_FTr',
    'USG%': 'advanced_USG%',
    'AST': 'per-100-possessions_AST', 'TOV': 'per-100-possessions_TOV',
    'BadPass_per36': 'pbp_BadPass_per36', 'LostBall_per36': 'pbp_LostBall_per36',
    'ORB': 'per-100-possessions_ORB', 'DRB': 'per-100-possessions_DRB', 'STL': 'per-100-possessions_STL',
    'BLK': 'per-100-possessions_BLK', 'PF': 'per-100-possessions_PF',
    'avg_dist': 'shooting_Dist.', 'fga_0_3': 'shooting_0-3', 'fga_3_10': 'shooting_3-10',
    'fga_10_16': 'shooting_10-16', 'fga_16_3P': 'shooting_16-3P', 'fga_3P': 'shooting_3P',
    'dunk_pct_fga': 'shooting_%FGA',
    'shoot_fouls_drawn_per36': 'pbp_Shoot.1_per36', 'off_fouls_drawn_per36': 'pbp_Off..1_per36',
    'And1_per36': 'pbp_And1_per36', 'Blkd_per36': 'pbp_Blkd_per36',
}


# ---------------------------------------------------------------- data
def load_data(path):
    df = pd.read_csv(path, low_memory=False)
    return df[df['Player'] != 'League Average'].reset_index(drop=True)


def build_features(df):
    d = df.copy()
    for c in ['BadPass', 'LostBall', 'Shoot.1', 'Off..1', 'And1', 'Blkd']:      # season totals -> per 36 min
        d[f'pbp_{c}_per36'] = d[f'play-by-play_{c}'] / d['play-by-play_MP'] * 36
    X = d[list(FEATURES.values())].apply(pd.to_numeric, errors='coerce').fillna(0)
    X.columns = list(FEATURES)
    return X


# ---------------------------------------------------------------- detection
def detect_season(X):
    """Score every player of ONE season. Higher score = more unusual."""
    Xs = StandardScaler().fit_transform(X)
    pca = PCA(n_components=0.90, random_state=SEED).fit(Xs)
    Z = pca.transform(Xs)

    s = pd.DataFrame(index=X.index)
    s['isolation_forest'] = -IsolationForest(n_estimators=500, random_state=SEED).fit(Z).score_samples(Z)
    s['lof'] = -LocalOutlierFactor(n_neighbors=20).fit(Z).negative_outlier_factor_
    s['mahalanobis'] = MinCovDet(random_state=SEED).fit(Z).mahalanobis(Z)
    p9 = PCA(n_components=9, random_state=SEED).fit(Xs)
    s['recon_error'] = ((Xs - p9.inverse_transform(p9.transform(Xs))) ** 2).sum(axis=1)
    s['gmm_nll'] = -GaussianMixture(n_components=3, covariance_type='diag', n_init=5,
                                    random_state=SEED).fit(Z).score_samples(Z)
    for m in METHODS:
        s[m + '_flag'] = s[m] >= s[m].quantile(1 - TOP_PCT)
        s[m + '_rank'] = s[m].rank(ascending=False)
    s['votes'] = s[[m + '_flag' for m in METHODS]].sum(axis=1)
    s['mean_rank'] = s[[m + '_rank' for m in METHODS]].mean(axis=1)

    # for plotting
    s['pc1'], s['pc2'] = Z[:, 0], Z[:, 1]
    s['var_pc1'], s['var_pc2'] = pca.explained_variance_ratio_[:2]
    s['cluster'] = KMeans(n_clusters=N_CLUSTERS, n_init=10, random_state=SEED).fit_predict(Z)

    # why: largest gaps from the league median (robust z = distance / (1.4826 * MAD))
    med = X.median(); mad = (X - med).abs().median().replace(0, np.nan)
    rz = (X - med) / (1.4826 * mad)
    top = rz.abs().apply(lambda r: list(r.dropna().sort_values(ascending=False).index[:4]), axis=1)
    s['top_features'] = top
    s['why_unusual'] = ['; '.join(f"{c} ({rz.loc[i, c]:+.1f})" for c in top[i]) for i in X.index]
    return s


def run_all(path):
    df = load_data(path)
    X = build_features(df)
    parts = []
    for season, idx in df.groupby('Season').groups.items():
        r = detect_season(X.loc[idx]); r['Season'] = season; parts.append(r)
    scores = pd.concat(parts)
    meta = df[['player_id', 'Player', 'advanced_Team', 'advanced_Pos', 'advanced_Age', 'advanced_MP']].rename(
        columns={'advanced_Team': 'Team', 'advanced_Pos': 'Pos', 'advanced_Age': 'Age', 'advanced_MP': 'MP'})
    res = meta.join(scores)
    res['consensus'] = res['votes'] >= MIN_VOTES
    res = res.sort_values(['Season', 'votes', 'mean_rank'], ascending=[True, False, True])
    return df, res


# ---------------------------------------------------------------- tables
def season_summary(res):
    n = res.groupby('Season').size().rename('players')
    c = res.groupby('Season')['consensus'].sum().rename('consensus anomalies')
    agree = res.groupby('Season')[METHODS].apply(
        lambda d: d.corr(method='spearman').values[np.triu_indices(5, 1)].mean()).rename('method agreement')
    return pd.concat([n, c, (c / n * 100).round(1).rename('% of players'), agree.round(2)], axis=1)


def top_n(res, n=10):
    """Most extreme player-seasons by average rank over the five methods (one season per player)."""
    t = res.sort_values('mean_rank').drop_duplicates('player_id').head(n)
    return t[['Player', 'Season', 'Team', 'Pos', 'votes', 'mean_rank', 'why_unusual']].round(1).reset_index(drop=True)


def repeat_table(res):
    rep = (res[res['consensus']].groupby(['player_id', 'Player'])
           .agg(seasons_flagged=('Season', 'nunique'), seasons=('Season', lambda s: ', '.join(sorted(s))))
           .reset_index())
    rep = rep.merge(res.groupby('player_id')['Season'].nunique().rename('seasons_in_data'), on='player_id')
    return rep.sort_values(['seasons_flagged', 'Player'], ascending=[False, True]).reset_index(drop=True)


def explain(res, player, season=None):
    """Print how the five methods ranked a player and which stats make them unusual."""
    d = res[res['Player'].str.contains(player, case=False, regex=False)]
    if season: d = d[d['Season'] == season]
    for _, r in d.iterrows():
        n = (res['Season'] == r['Season']).sum()
        print(f"{r['Player']}  {r['Season']}  {r['Team']} {r['Pos']}   votes={int(r['votes'])}/5   consensus={r['consensus']}")
        print('  rank among', n, 'players:', ', '.join(f"{m}={int(r[m + '_rank'])}" for m in METHODS))
        print('  why:', r['why_unusual'], '\n')


# ---------------------------------------------------------------- plots
def plot_season(res, season, figsize=(11, 8), save=None):
    """PC1 vs PC2 for one season, colored by K-means cluster, consensus anomalies circled and labeled."""
    d = res[res['Season'] == season]; a = d[d['consensus']]
    fig, ax = plt.subplots(figsize=figsize)
    ax.scatter(d['pc1'], d['pc2'], c=d['cluster'], cmap='tab10', s=28, alpha=.55)
    ax.scatter(a['pc1'], a['pc2'], s=170, facecolors='none', edgecolors='crimson', linewidths=2)
    for _, r in a.iterrows():
        ax.annotate(r['Player'], (r['pc1'], r['pc2']), fontsize=8, xytext=(6, 5), textcoords='offset points')
    ax.set_xlabel(f"PC1 ({d['var_pc1'].iat[0]:.0%} of variance)"); ax.set_ylabel(f"PC2 ({d['var_pc2'].iat[0]:.0%} of variance)")
    ax.set_title(f'{season}: players by style (color = K-means cluster), consensus anomalies circled')
    plt.tight_layout()
    if save: plt.savefig(save, dpi=150)
    plt.show()


def plot_summary(res):
    s = season_summary(res)
    fig, ax = plt.subplots(1, 2, figsize=(13, 4))
    s['consensus anomalies'].plot.bar(ax=ax[0], color='crimson'); ax[0].set_title('Consensus anomalies per season'); ax[0].set_xlabel('')
    s['method agreement'].plot(ax=ax[1], marker='o'); ax[1].set_ylim(0, 1); ax[1].set_title('Agreement between methods'); ax[1].set_xlabel('')
    plt.tight_layout(); plt.show()


def plot_repeat_heatmap(res, top=25, save=None):
    rep = repeat_table(res).head(top)
    hm = res[res['player_id'].isin(rep['player_id'])].pivot_table(index='Player', columns='Season', values='votes', aggfunc='max')
    hm = hm.loc[rep.set_index('Player').loc[hm.index, 'seasons_flagged'].sort_values(ascending=False).index]
    plt.figure(figsize=(12, 9))
    sns.heatmap(hm, annot=True, fmt='.0f', cmap='Reds', vmin=0, vmax=5, linewidths=.5, linecolor='white',
                cbar_kws={'label': 'methods flagging (of 5)'}, mask=hm.isna())
    plt.title('Repeat anomalies: votes per season (blank = under 500 MP)'); plt.tight_layout()
    if save: plt.savefig(save, dpi=150)
    plt.show()


def plot_reasons(res, top=14):
    r = res[res['consensus']].explode('top_features')
    fs = r.groupby(['top_features', 'Season']).size().unstack(fill_value=0).reindex(columns=sorted(res['Season'].unique()), fill_value=0)
    plt.figure(figsize=(12, 6))
    sns.heatmap(fs.loc[fs.sum(axis=1).sort_values(ascending=False).head(top).index], annot=True, fmt='d',
                cmap='Blues', linewidths=.5, linecolor='white')
    plt.title('Why players are consensus anomalies: top-4 feature counts per season'); plt.ylabel(''); plt.xlabel('')
    plt.tight_layout(); plt.show()
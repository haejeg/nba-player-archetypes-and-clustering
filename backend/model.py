"""Player archetypes and team comparisons behind the Players and Teams pages.

Reproduces notebooks/archetypes/kmeans_across_seasons.ipynb with the same features, per-season
(era) standardization, PCA and K-Means seed, so the cluster ids match the notebook's
player_archetypes.csv. On top of the notebook it adds:

  * readable archetype names, chosen from each cluster's average stats (not hard-coded ids,
    so a re-run that shuffles cluster numbers still gets the right names)
  * each player-season's rank among the same archetype, in that season and across all seasons
  * how unusual a player is for their archetype (distance from the cluster centre) and their
    second-closest archetype
  * nearest player-season comps
  * team-season similarity: roster mix (archetype minutes + usage share), playing style
    (minutes-weighted player style profile), or a blend of the two

Everything is computed once when the server starts (a few seconds) and kept in memory.
"""
from __future__ import annotations

import math
import time
import warnings

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import pairwise_distances

from config import REPO, TEAM_ALIASES, TEAM_NAMES

DATA = REPO / "data/processed/multi-season"

# ---------- must match the notebook ------------------------------------------

START_SEASON = "13-14"
K = 8  # the notebook still uses K = 7: change it there too for its saved labels to match
ROTATION = 0.08  # rotation player = 8%+ of team minutes
SEED = 42

FEATURES = [
    'per-100-possessions_FGA', 'per-100-possessions_3PA', 'per-100-possessions_FTA', 'per-100-possessions_PTS',
    'per-100-possessions_AST', 'per-100-possessions_TOV', 'per-100-possessions_ORB', 'per-100-possessions_DRB',
    'per-100-possessions_STL', 'per-100-possessions_BLK', 'per-100-possessions_PF',
    'advanced_TS%', 'advanced_3PAr', 'advanced_FTr', 'advanced_ORB%', 'advanced_DRB%', 'advanced_AST%',
    'advanced_STL%', 'advanced_BLK%', 'advanced_TOV%', 'advanced_USG%',
    'shooting_Dist.', 'shooting_0-3', 'shooting_3-10', 'shooting_10-16', 'shooting_16-3P', 'shooting_3P',
    'shooting_2P.2', 'shooting_3P.2', 'shooting_%FGA', 'shooting_%3PA',
    'play-by-play_BadPass', 'play-by-play_LostBall', 'play-by-play_Shoot', 'play-by-play_Off.',
    'play-by-play_PGA', 'play-by-play_And1',
]
PBP_TOTALS = ['play-by-play_BadPass', 'play-by-play_LostBall', 'play-by-play_Shoot',
              'play-by-play_Off.', 'play-by-play_PGA', 'play-by-play_And1']

CHAMPIONS = {
    '13-14': 'SAS', '14-15': 'GSW', '15-16': 'CLE', '16-17': 'GSW', '17-18': 'GSW',
    '18-19': 'TOR', '19-20': 'LAL', '20-21': 'MIL', '21-22': 'GSW', '22-23': 'DEN',
    '23-24': 'BOS', '24-25': 'OKC', '25-26': 'NYK',
}

# ---------- archetype names ---------------------------------------------------

# Fixed order = colour slot on the page, so an archetype keeps its colour whatever its cluster id.
ARCHETYPES = [
    ("creator", "Primary Creators",
     "High-usage stars who score and set up others. The offense runs through them."),
    ("scorer", "Secondary Creators",
     "Volume shot-makers, many from three, who create their own shot without running the offense."),
    ("playmaker", "Pass-first guards",
     "Connectors with a high assist rate on moderate usage, who move the ball and defend."),
    ("shooter", "Floor spacers",
     "Low-usage spacers. Most of their shots are threes."),
    ("forward", "Defensive wings",
     "Low-usage wings and forwards who defend, get steals and rebound, with some spacing."),
    ("bigscorer", "Hub bigs",
     "High-usage bigs the offense runs through: they score inside, rebound and pass."),
    ("rimbig", "Rim-running centers",
     "Traditional centres: rim finishes, offensive boards, blocks, almost no threes."),
    ("stretchbig", "Stretch/role bigs",
     "Lower-usage bigs who rebound and protect the rim, and take some threes."),
]
ARCH_NAME = {k: n for k, n, _ in ARCHETYPES}


def name_clusters(c: pd.DataFrame) -> dict[int, str]:
    """Map cluster id -> archetype key from cluster-average raw stats, taking the clearest match first.

    `c` is indexed by cluster with columns usg, pts, ast, trb, tpa, tpar, stl.
    """
    z = (c - c.mean()) / c.std(ddof=0).replace(0, 1)
    rules = [  # (key, score) - each picks the best remaining cluster
        ("creator", z.usg + z.pts + z.ast),
        ("rimbig", z.trb - z.tpar - z.usg),
        ("bigscorer", z.trb + z.usg),
        ("stretchbig", z.trb),
        ("playmaker", z.ast),
        ("scorer", z.pts + z.usg),
        ("shooter", z.tpar - z.trb),
        ("forward", z.stl - z.usg),
    ]
    left, out = set(c.index), {}
    for key, score in rules:
        if not left:
            break
        best = score.loc[sorted(left)].idxmax()
        out[int(best)] = key
        left.discard(best)
    for cl in sorted(left):  # only if K > 8
        out[int(cl)] = f"cluster{cl}"
        ARCH_NAME.setdefault(f"cluster{cl}", f"Cluster {cl}")
    return out


# ---------- stats shown on the Players page -----------------------------------

# key, column, label, format, which direction is good (for colouring only; rank #1 = highest)
STATS = [
    ("mp", "advanced_MP", "Minutes", "int", "high"),
    ("g", "advanced_G", "Games", "int", "high"),
    ("mpg", "per-game_MP", "MIN/G", "1", "high"),
    ("pts", "per-game_PTS", "PTS/G", "1", "high"),
    ("trb", "per-game_TRB", "REB/G", "1", "high"),
    ("ast", "per-game_AST", "AST/G", "1", "high"),
    ("stl", "per-game_STL", "STL/G", "1", "high"),
    ("blk", "per-game_BLK", "BLK/G", "1", "high"),
    ("tov", "per-game_TOV", "TOV/G", "1", "low"),
    ("fg", "per-game_FG%", "FG%", "pct", "high"),
    ("fg3", "per-game_3P%", "3P%", "pct", "high"),
    ("fg3a", "per-game_3PA", "3PA/G", "1", "high"),
    ("ft", "per-game_FT%", "FT%", "pct", "high"),
    ("ts", "advanced_TS%", "TS%", "pct", "high"),
    ("usg", "advanced_USG%", "USG%", "1", "high"),
    ("per", "advanced_PER", "PER", "1", "high"),
    ("bpm", "advanced_BPM", "BPM", "1", "high"),
    ("ws", "advanced_WS", "Win Shares", "1", "high"),
]
STAT_KEYS = [s[0] for s in STATS]
STAT_LABEL = {s[0]: s[2] for s in STATS}
STANDING_STATS = ["pts", "trb", "ast", "stl", "blk", "tov", "fg", "fg3", "ft", "ts", "usg", "per", "bpm", "ws"]
ANOMALY_UNUSUAL = 93 # anomaly = Unusual score (distance from own archetype centre, percentile) at or above this
MIN_3PA, MIN_FTA = 50, 25  # season attempts needed before 3P% / FT% are ranked (1-for-1 isn't 100%)
STANDOUTS = 4  # starred stats in the player drawer: biggest |z| vs same-season archetype peers


def _num(x, nd=3):
    """JSON-safe number: NaN/inf -> None, numpy -> float, rounded."""
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, nd)


# ---------- the model ---------------------------------------------------------

class Model:
    def __init__(self):
        t0 = time.time()
        with warnings.catch_warnings():  # pandas "highly fragmented" noise from adding columns one by one
            warnings.simplefilter("ignore", pd.errors.PerformanceWarning)
            self._players()
            self._teams()
        self.built_seconds = round(time.time() - t0, 1)

    # ----- players -----

    def _players(self):
        df = pd.read_csv(DATA / "player_seasons_500mp.csv")
        df = df[df["Season"] >= START_SEASON].reset_index(drop=True)

        # features exactly as in the notebook (play-by-play totals -> per 36)
        F = df[FEATURES].copy()
        for col in PBP_TOTALS:
            F[col] = F[col] / df["play-by-play_MP"] * 36
        X = F.fillna(0)
        X_era = X.groupby(df["Season"]).transform(lambda s: (s - s.mean()) / s.std()).fillna(0)
        self.pca = PCA(n_components=0.80).fit(X_era)
        P = self.pca.transform(X_era)
        km = KMeans(n_clusters=K, n_init=20, random_state=SEED).fit(P)
        D = km.transform(P)  # distance from every player-season to every cluster centre

        df["cluster"] = km.labels_
        cent = pd.DataFrame({
            "usg": df["advanced_USG%"], "pts": df["per-100-possessions_PTS"], "ast": df["per-100-possessions_AST"],
            "trb": df["per-100-possessions_TRB"], "tpa": df["per-100-possessions_3PA"], "tpar": df["advanced_3PAr"],
            "stl": df["per-100-possessions_STL"],
        }).groupby(df["cluster"]).mean()
        self.cluster_key = name_clusters(cent)
        base = [k for k, _, _ in ARCHETYPES]
        found = set(self.cluster_key.values())
        self.arch_order = [k for k in base if k in found] + sorted(found - set(base))
        key_of_col = [self.cluster_key[c] for c in range(K)]  # D column -> archetype key
        df["arch"] = df["cluster"].map(self.cluster_key)

        own = D[np.arange(len(df)), km.labels_]
        D2 = D.copy()
        D2[np.arange(len(df)), km.labels_] = np.inf
        second = D2.argmin(axis=1)
        df["second"] = [key_of_col[c] for c in second]
        df["dist"] = own
        df["hybrid"] = own / D2.min(axis=1)  # 1.0 = exactly between two archetypes
        # 0-100: share of the archetype (all seasons) that sits closer to its centre than this player
        df["unusual"] = df.groupby("arch")["dist"].rank(pct=True) * 100
        inv = 1 / np.maximum(D, 1e-9)
        self.resemblance = inv / inv.sum(axis=1, keepdims=True)  # rows sum to 1
        self.key_of_col = key_of_col

        # does this reproduce the notebook's saved labels?
        self.notebook_agreement = None
        saved = DATA / "player_archetypes.csv"
        if saved.exists():
            s = pd.read_csv(saved).merge(df[["player_id", "Season", "cluster"]], on=["player_id", "Season"],
                                         suffixes=("_nb", ""))
            if len(s):
                self.notebook_agreement = round(float((s["cluster_nb"] == s["cluster"]).mean()), 4)

        # stats for display; noisy percentages need a minimum number of attempts
        S = pd.DataFrame({k: df[col] for k, col, *_ in STATS})
        S.loc[df["per-game_3PA"] * df["advanced_G"] < MIN_3PA, "fg3"] = np.nan
        S.loc[df["per-game_FTA"] * df["advanced_G"] < MIN_FTA, "ft"] = np.nan
        for k in ("fg", "fg3", "ft", "ts"):  # 0.512 -> 51.2
            S[k] = S[k] * 100

        # rank #1 = highest, within archetype + season and within archetype over all seasons
        gs, ga = [df["arch"], df["Season"]], df["arch"]
        self.rank_season = S.groupby(gs).rank(ascending=False, method="min")
        self.rank_all = S.groupby(ga).rank(ascending=False, method="min")
        self.pct_season = S.groupby(gs).rank(pct=True) * 100
        self.pct_all = S.groupby(ga).rank(pct=True) * 100
        mean, std = S.groupby(gs).transform("mean"), S.groupby(gs).transform("std")
        self.z_season = (S - mean) / std.replace(0, np.nan)
        self.n_season = S.groupby(gs).count()  # non-null peers per stat
        self.n_all = S.groupby(ga).count()
        self.league_pct = S.groupby(df["Season"]).rank(pct=True) * 100  # vs every player that season

        # Arch rank (0-100): overall standing among archetype peers = the average of the player's percentiles in
        # STANDING_STATS (TOV/G flipped, so fewer is better; 3P%/FT% skipped below the attempt minimums),
        # re-ranked as a percentile inside the same group. Season scope vs same season, all scope vs every season.
        for name, pct, grp in (("standing_season", self.pct_season, gs), ("standing_all", self.pct_all, ga)):
            p = pct[STANDING_STATS].copy()
            p["tov"] = 100 - p["tov"]
            df[name] = p.mean(axis=1, skipna=True).groupby(grp).rank(pct=True) * 100

        # "positive" anomaly filter: above the same-season archetype median in each starred standout stat
        # (top STANDOUTS by |z|, same rule as player()); TOV/G may be on either side of the median
        absz = self.z_season.drop(columns="g").abs().to_numpy()
        top = np.argsort(-np.nan_to_num(absz, nan=-np.inf), axis=1, kind="stable")[:, :STANDOUTS]
        above = (S > S.groupby(gs).transform("median")).drop(columns="g").to_numpy()
        cols = [k for k in STAT_KEYS if k != "g"]
        df["standouts"] = [[cols[j] for j in top[i] if not np.isnan(absz[i, j])] for i in range(len(df))]
        df["positive"] = [all(cols[j] == "tov" or above[i, j] for j in top[i] if not np.isnan(absz[i, j]))
                          for i in range(len(df))]

        # team label: traded players list every team they played for, most minutes first
        mins = pd.read_csv(DATA / "player_team_minutes.csv")
        mins = mins[mins["Season"] >= START_SEASON]
        teams_of = (mins.sort_values("MP", ascending=False)
                        .assign(Team=lambda m: m["Team"].map(lambda t: TEAM_ALIASES.get(t, t)))
                        .groupby(["player_id", "Season"])["Team"].agg(list))
        df["teams"] = [teams_of.get((p, s), [t]) for p, s, t in zip(df["player_id"], df["Season"], df["advanced_Team"])]

        # anomaly = far from the centre of their own archetype (Unusual score), not the notebooks' anomaly pipeline;
        # "why" = the starred standout stats as z-scores vs same-season archetype peers
        df["anomaly"] = df["unusual"] >= ANOMALY_UNUSUAL
        z = self.z_season.drop(columns="g").to_numpy()
        df["anomaly_why"] = ["; ".join(f"{STAT_LABEL[cols[j]]} ({z[i, j]:+.1f})" for j in top[i] if not np.isnan(z[i, j]))
                             if a else None for i, a in enumerate(df["anomaly"])]

        self.df, self.S, self.P = df, S, P
        self.row_of = {(p, s): i for i, (p, s) in enumerate(zip(df["player_id"], df["Season"]))}
        self.seasons = sorted(df["Season"].unique(), reverse=True)

    def _row(self, i: int, scope: str = "season") -> dict:
        r = self.df.iloc[i]
        rk = self.rank_season if scope == "season" else self.rank_all
        return {
            "pid": r["player_id"], "player": r["Player"], "season": r["Season"], "teams": r["teams"],
            "pos": r["advanced_Pos"], "age": _num(r["advanced_Age"], 0), "arch": r["arch"], "second": r["second"],
            "unusual": _num(r["unusual"], 1), "hybrid": _num(r["hybrid"], 3), "anomaly": bool(r["anomaly"]),
            "positive": bool(r["positive"]),
            "standing": _num(r["standing_season" if scope == "season" else "standing_all"], 1),
            "v": [_num(x, 1) for x in self.S.iloc[i].values],
            "r": [None if pd.isna(x) else int(x) for x in rk.iloc[i].values],
        }

    def players(self, season: str, scope: str) -> dict:
        """Every player-season for `season` ('all' = every season), with ranks inside their archetype."""
        idx = np.arange(len(self.df)) if season == "all" else np.flatnonzero(self.df["Season"].values == season)
        n = self.n_season if scope == "season" else self.n_all
        groups = {("|".join(k) if isinstance(k, tuple) else f"{k}|all"): [int(x) for x in row.values]
                  for k, row in n.iterrows()}
        return {"season": season, "scope": scope, "rows": [self._row(i, scope) for i in idx], "groups": groups}

    def player(self, pid: str, season: str) -> dict:
        i = self.row_of.get((pid, season))
        if i is None:
            raise KeyError(f"no 500+ minute season for {pid} in {season}")
        r, df = self.df.iloc[i], self.df
        arch = r["arch"]

        def stat_block(k_i, key):
            return {
                "key": key, "value": _num(self.S.iloc[i, k_i], 1),
                "rank_season": None if pd.isna(self.rank_season.iloc[i, k_i]) else int(self.rank_season.iloc[i, k_i]),
                "n_season": int(self.n_season.loc[(arch, season), key]),
                "pct_season": _num(self.pct_season.iloc[i, k_i], 1),
                "rank_all": None if pd.isna(self.rank_all.iloc[i, k_i]) else int(self.rank_all.iloc[i, k_i]),
                "n_all": int(self.n_all.loc[arch, key]),
                "pct_all": _num(self.pct_all.iloc[i, k_i], 1),
                "pct_league": _num(self.league_pct.iloc[i, k_i], 1),
                "z": _num(self.z_season.iloc[i, k_i], 2),
                "peer_median": _num(self.S.loc[(df["arch"] == arch) & (df["Season"] == season), key].median(), 1),
            }

        stats = [stat_block(j, k) for j, k in enumerate(STAT_KEYS)]

        # nearest player-seasons in style space (other players only, best season per player)
        d = np.linalg.norm(self.P - self.P[i], axis=1)
        order, seen, comps = np.argsort(d), {r["player_id"]}, []
        for j in order:
            pj = df.iloc[j]
            if pj["player_id"] in seen:
                continue
            seen.add(pj["player_id"])
            comps.append({"pid": pj["player_id"], "player": pj["Player"], "season": pj["Season"],
                          "teams": pj["teams"], "arch": pj["arch"], "distance": _num(d[j], 2)})
            if len(comps) == 6:
                break

        career = [{"season": c["Season"], "arch": c["arch"], "teams": c["teams"], "unusual": _num(c["unusual"], 1),
                   "mp": _num(c["advanced_MP"], 0), "bpm": _num(c["advanced_BPM"], 1)}
                  for _, c in df[df["player_id"] == r["player_id"]].sort_values("Season").iterrows()]

        resemblance = sorted(({"arch": self.key_of_col[c], "share": _num(self.resemblance[i, c], 3)}
                              for c in range(K)), key=lambda x: -x["share"])
        return {
            **self._row(i), "anomaly_why": r["anomaly_why"] if isinstance(r["anomaly_why"], str) else None, "stats": stats,
            "standouts": r["standouts"], "comps": comps, "career": career,
            "standing_season": _num(r["standing_season"], 1), "standing_all": _num(r["standing_all"], 1),
            "resemblance": resemblance,
            "peers_season": int(((df["arch"] == arch) & (df["Season"] == season)).sum()),
            "peers_all": int((df["arch"] == arch).sum()),
        }

    # ----- teams -----

    def _teams(self):
        df = self.df
        mins = pd.read_csv(DATA / "player_team_minutes.csv")
        mins = mins[mins["Season"] >= START_SEASON]
        standings = pd.read_csv(DATA / "team_standings.csv")
        extra = pd.read_csv(DATA / "player_data_merged.csv", usecols=["player_id", "Season", "advanced_USG%", "advanced_BPM"])

        roster = (mins.merge(df[["player_id", "Season", "arch"]], on=["player_id", "Season"], how="left")
                      .merge(extra, on=["player_id", "Season"], how="left"))
        roster["arch"] = roster["arch"].fillna("low")
        roster["advanced_USG%"] = roster["advanced_USG%"].fillna(roster["advanced_USG%"].median())
        g = ["Season", "Team"]
        roster["minutes_share"] = roster["MP"] / roster.groupby(g)["MP"].transform("sum")
        roster["plays"] = roster["MP"] * roster["advanced_USG%"]
        roster["usage_share"] = roster["plays"] / roster.groupby(g)["plays"].transform("sum")
        roster = roster.sort_values(["Season", "Team", "MP"], ascending=[True, True, False]).reset_index(drop=True)

        A = self.arch_order

        def mix(col):
            return roster.pivot_table(index=g, columns="arch", values=col, aggfunc="sum", fill_value=0) \
                         .reindex(columns=A, fill_value=0)

        mm, mu = mix("minutes_share"), mix("usage_share")
        rot = roster[roster["minutes_share"] >= ROTATION]
        conc = roster.groupby(g).agg(top_usage=("usage_share", "max"))
        conc["n_rotation"] = rot.groupby(g).size()
        bpm = roster.assign(w=roster["MP"] * roster["advanced_BPM"].fillna(0)).groupby(g)[["w", "MP"]].sum()
        conc["team_bpm"] = bpm["w"] / bpm["MP"]

        # playing style: minutes-weighted average of the team's players' PCA style scores
        rows = [self.row_of.get(k) for k in zip(roster["player_id"], roster["Season"])]
        has = np.array([r is not None for r in rows])
        R = roster[has].copy()
        Pm = self.P[[r for r in rows if r is not None]]
        W = R["MP"].to_numpy()[:, None]
        style = (pd.DataFrame(Pm * W, index=pd.MultiIndex.from_frame(R[g])).groupby(level=[0, 1]).sum()
                 .div(R.groupby(g)["MP"].sum().to_numpy()[:, None]))
        style = style.reindex(mm.index).fillna(0)

        T = (conc.join(mm).reset_index()
                 .merge(standings[["Season", "Team", "WINS", "LOSSES", "WinPCT"]], on=g, how="left"))
        T["code"] = T["Team"].map(lambda t: TEAM_ALIASES.get(t, t))
        T["name"] = T["code"].map(TEAM_NAMES)
        T["champion"] = T["Season"].map(CHAMPIONS) == T["Team"]
        T["contender"] = T["champion"] | (T["WinPCT"] >= 0.60)
        T["n_rotation"] = T["n_rotation"].fillna(0)

        # team Arch rank: minutes-weighted average of its players' Arch rank (vs same-archetype, same-season peers;
        # 500+ minute players only), then its rank among that season's teams (#1 = highest)
        stand = np.array([df["standing_season"].iat[r] if r is not None else np.nan for r in rows])
        agg = (roster.assign(s=stand, w=np.where(np.isnan(stand), 0, roster["MP"]))
                     .assign(sw=lambda x: x["s"].fillna(0) * x["w"]).groupby(g)[["sw", "w"]].sum())
        T = T.merge((agg["sw"] / agg["w"].replace(0, np.nan)).rename("arch_agg").reset_index(), on=g, how="left")
        T["arch_agg_rank"] = T.groupby("Season")["arch_agg"].rank(ascending=False, method="min")
        T["n_season"] = T.groupby("Season")["Team"].transform("size")
        self.T, self.roster = T, roster
        self.mix_m, self.mix_u = mm.to_numpy(), mu.to_numpy()
        self.team_row = {(c, s): i for i, (c, s) in enumerate(zip(T["code"], T["Season"]))}

        # distances between every pair of team-seasons, three ways
        Mx = np.hstack([self.mix_m, self.mix_u])
        St = style.to_numpy()
        St = (St - St.mean(0)) / St.std(0)
        dm, ds = pairwise_distances(Mx), pairwise_distances(St)
        off = ~np.eye(len(T), dtype=bool)
        dm, ds = dm / np.median(dm[off]), ds / np.median(ds[off])
        self.dist = {"mix": dm, "style": ds, "blend": (dm + ds) / 2}
        self.sorted_d = {b: np.sort(d[np.triu_indices(len(T), 1)]) for b, d in self.dist.items()}

    def similarity(self, basis: str, d) -> float:
        """0-100: share of all team-season pairs that are LESS alike than this pair."""
        s = self.sorted_d[basis]
        return 100 * (1 - np.searchsorted(s, d, side="right") / len(s))

    def _team_summary(self, i: int, roster_size: int = 0) -> dict:
        t = self.T.iloc[i]
        out = {
            "code": t["code"], "name": t["name"], "season": t["Season"],
            "wins": None if pd.isna(t["WINS"]) else int(t["WINS"]),
            "losses": None if pd.isna(t["LOSSES"]) else int(t["LOSSES"]),
            "winpct": _num(t["WinPCT"]), "champion": bool(t["champion"]), "contender": bool(t["contender"]),
            "team_bpm": _num(t["team_bpm"], 2), "top_usage": _num(t["top_usage"]),
            "n_rotation": int(t["n_rotation"]),
            "arch_agg": _num(t["arch_agg"], 1),
            "arch_agg_rank": None if pd.isna(t["arch_agg_rank"]) else int(t["arch_agg_rank"]),
            "n_season": int(t["n_season"]),
            "mix_minutes": [_num(x) for x in self.mix_m[i]], "mix_usage": [_num(x) for x in self.mix_u[i]],
        }
        if roster_size:
            r = self.roster[(self.roster["Season"] == t["Season"]) & (self.roster["Team"] == t["Team"])]
            out["roster"] = [{"pid": p["player_id"], "player": p["Player"], "arch": p["arch"],
                              "mp": _num(p["MP"], 0), "min_share": _num(p["minutes_share"]),
                              "usg_share": _num(p["usage_share"]), "bpm": _num(p["advanced_BPM"], 1),
                              "standing": _num(self.df["standing_season"].iat[self.row_of[(p["player_id"], p["Season"])]], 1)
                                          if (p["player_id"], p["Season"]) in self.row_of else None,
                              "has_profile": (p["player_id"], p["Season"]) in self.row_of}
                             for _, p in r.head(roster_size).iterrows()]
        return out

    def _pool(self, i: int, pool: str, other_franchises: bool) -> np.ndarray:
        T = self.T
        m = np.ones(len(T), dtype=bool)
        m[i] = False
        if pool == "past":
            m &= (T["Season"] < T["Season"].iloc[i]).to_numpy()
        elif pool == "winners":
            m &= T["contender"].to_numpy()
        elif pool == "champions":
            m &= T["champion"].to_numpy()
        if other_franchises:
            m &= (T["code"] != T["code"].iloc[i]).to_numpy()
        return np.flatnonzero(m)

    def team(self, code: str, season: str, basis: str = "blend", pool: str = "all",
             other_franchises: bool = False, n: int = 10) -> dict:
        i = self.team_row.get((code, season))
        if i is None:
            raise KeyError(f"no team {code} in {season}")
        cand = self._pool(i, pool, other_franchises)
        d = self.dist[basis][i, cand]
        top = cand[np.argsort(d)[:n]]
        return {
            "basis": basis, "pool": pool, "other_franchises": other_franchises,
            "team": self._team_summary(i, roster_size=10),
            "matches": [{**self._team_summary(j, roster_size=10),
                         "distance": _num(self.dist[basis][i, j]),
                         "similarity": _num(self.similarity(basis, self.dist[basis][i, j]), 1),
                         "sim_mix": _num(self.similarity("mix", self.dist["mix"][i, j]), 1),
                         "sim_style": _num(self.similarity("style", self.dist["style"][i, j]), 1)}
                        for j in top],
        }

    def teams(self, season: str, basis: str = "blend") -> dict:
        """Every team in a season with its closest earlier team and closest earlier champion."""
        out = []
        for i in np.flatnonzero(self.T["Season"].values == season):
            row = self._team_summary(i)
            for label, pool in (("best", "past"), ("best_champion", "champions")):
                cand = self._pool(i, pool, False)
                if pool == "champions":  # earlier champions only, unless it's the first season
                    earlier = cand[(self.T["Season"].values[cand] < season)]
                    cand = earlier if len(earlier) else cand
                if not len(cand):
                    cand = self._pool(i, "all", False)
                j = cand[np.argmin(self.dist[basis][i, cand])]
                t = self.T.iloc[j]
                row[label] = {"code": t["code"], "name": t["name"], "season": t["Season"],
                              "champion": bool(t["champion"]), "contender": bool(t["contender"]),
                              "wins": None if pd.isna(t["WINS"]) else int(t["WINS"]),
                              "losses": None if pd.isna(t["LOSSES"]) else int(t["LOSSES"]),
                              "similarity": _num(self.similarity(basis, self.dist[basis][i, j]), 1)}
            out.append(row)
        out.sort(key=lambda r: -(r["winpct"] or 0))
        return {"season": season, "basis": basis, "teams": out}

    # ----- metadata -----

    def meta(self) -> dict:
        df, arch_desc = self.df, {k: d for k, _, d in ARCHETYPES}
        archetypes = []
        for slot, key in enumerate(self.arch_order):
            sub = df[df["arch"] == key]
            ex = sub.nlargest(5, "advanced_VORP")
            archetypes.append({
                "key": key, "name": ARCH_NAME[key], "description": arch_desc.get(key, ""), "slot": slot + 1,
                "cluster": next(c for c, k in self.cluster_key.items() if k == key),
                "count": int(len(sub)),
                "by_season": {s: int(v) for s, v in sub["Season"].value_counts().items()},
                "signature": {k: _num(self.S.loc[sub.index, k].mean(), 1) for k in ("pts", "trb", "ast", "fg3a", "usg", "ts")},
                "examples": [{"pid": e["player_id"], "player": e["Player"], "season": e["Season"]} for _, e in ex.iterrows()],
            })
        teams = sorted({c for c in self.T["code"]}, key=lambda c: TEAM_NAMES.get(c, c))
        return {
            "seasons": self.seasons, "default_season": self.seasons[0],
            "archetypes": archetypes,
            "stats": [{"key": k, "label": lab, "fmt": f, "better": b} for k, _, lab, f, b in STATS],
            "teams": [{"code": c, "name": TEAM_NAMES.get(c, c)} for c in teams],
            "champions": {s: TEAM_ALIASES.get(t, t) for s, t in CHAMPIONS.items()},
            "model": {"k": K, "pca_components": int(self.pca.n_components_),
                      "pca_variance": _num(self.pca.explained_variance_ratio_.sum()),
                      "player_seasons": int(len(df)), "team_seasons": int(len(self.T)),
                      "notebook_agreement": self.notebook_agreement, "start_season": START_SEASON,
                      "rotation": ROTATION, "min_3pa": MIN_3PA, "min_fta": MIN_FTA,
                      "built_seconds": self.built_seconds},
        }


_model: Model | None = None


def get() -> Model:
    global _model
    if _model is None:
        _model = Model()
    return _model

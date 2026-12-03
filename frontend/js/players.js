// Players: every player-season labelled with its archetype (kmeans across seasons), ranked against the
// same archetype, plus a detail drawer that shows how unusual the player is for that archetype.
import {
  $, $$, esc, api, META, setHash, fullSeason, archName, archColor, archPill, archDot, fmtStat, ordinal,
  stackBar, loading, errorBox, seasonOptions,
} from "./lib.js";

const COLSETS = {
  box: { label: "Box score", cols: ["mp", "g", "mpg", "pts", "trb", "ast", "stl", "blk", "tov"] },
  shoot: { label: "Shooting", cols: ["mp", "pts", "fg", "fg3", "fg3a", "ft", "ts"] },
  impact: { label: "Impact", cols: ["mp", "usg", "per", "bpm", "ws"] },
};
const PAGE = 60;

let S = {};          // view state (mirrors the URL)
let data = null;     // /api/players response
let shown = PAGE;
let root = null;
let drawerReq = 0;

const norm = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const stat = (k) => META.stats[META.statIndex[k]];

function readState(q) {
  const seasons = META.seasons;
  return {
    season: q.season === "all" || seasons.includes(q.season) ? q.season : META.default_season,
    arch: META.byKey[q.arch] ? q.arch : "",
    team: META.teams.some((t) => t.code === q.team) ? q.team : "",
    q: q.q || "",
    scope: q.scope === "all" ? "all" : "season",
    set: COLSETS[q.set] ? q.set : "box",
    sort: q.sort || "mp",
    dir: q.dir === "asc" ? "asc" : "desc",
    anom: q.anom === "1" || q.anom === "pos" ? q.anom : "",  // "" | "1" (all anomalies) | "pos" (row.positive, set in backend/model.py)
    p: q.p || "",
  };
}

function syncHash() {
  setHash("players", {
    season: S.season, arch: S.arch, team: S.team, q: S.q, scope: S.scope === "all" ? "all" : "",
    set: S.set === "box" ? "" : S.set, sort: S.sort === "mp" ? "" : S.sort, dir: S.dir === "desc" ? "" : S.dir,
    anom: S.anom, p: S.p,
  });
}

export function unmount() { closeDrawer(true); }

export async function render(el, { q }) {
  root = el;
  S = readState(q);
  shown = PAGE;
  el.innerHTML = `
    <div class="page-head">
      <div>
        <h1>Players</h1>
        <p>Every player-season with 500+ minutes since 2013-14, labelled with its archetype from one K-Means model fitted
          across all seasons. Ranks compare each player only with the same archetype, so you can see who stands out
          among their own kind.</p>
      </div>
    </div>
    <div class="filters">
      <label class="field">Season <select id="pSeason">${seasonOptions(META.seasons, S.season, true)}</select></label>
      <label class="field">Team <select id="pTeam"><option value="">All teams</option>${META.teams.map((t) =>
        `<option value="${t.code}"${t.code === S.team ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select></label>
      <label class="field grow">Search <input type="search" id="pSearch" placeholder="Player name…" value="${esc(S.q)}" autocomplete="off"></label>
      <div class="field">Rank against
        <div class="seg" id="pScope">
          <button data-v="season" class="${S.scope === "season" ? "on" : ""}" title="Same archetype, same season">Same season</button>
          <button data-v="all" class="${S.scope === "all" ? "on" : ""}" title="Same archetype, every season since 2013-14">All seasons</button>
        </div>
      </div>
      <div class="field">Columns
        <div class="seg" id="pSet">${Object.entries(COLSETS).map(([k, v]) =>
          `<button data-v="${k}" class="${S.set === k ? "on" : ""}">${v.label}</button>`).join("")}</div>
      </div>
      <div class="field">Anomalies
        <div class="seg" id="pAnom">
          <button data-v="" class="${!S.anom ? "on" : ""}">All players</button>
          <button data-v="1" class="${S.anom === "1" ? "on" : ""}" title="Unusual score 93+: among the 7% of their archetype furthest from its centre">Anomalies</button>
          <button data-v="pos" class="${S.anom === "pos" ? "on" : ""}" title="Anomalies (Unusual 93+) above their archetype's same-season median in every ★ standout stat (TOV/G may be either side)">Positive</button>
        </div>
      </div>
    </div>
    <div class="chips" id="pChips"></div>
    <div id="pArch"></div>
    <div id="pTable">${loading("Loading players…")}</div>
    <div class="drawer-back" id="pBack"></div>
    <aside class="drawer" id="pDrawer" aria-label="Player detail"></aside>`;

  $("#pSeason").onchange = (e) => { S.season = e.target.value; shown = PAGE; load(); };
  $("#pTeam").onchange = (e) => { S.team = e.target.value; shown = PAGE; draw(); };
  $("#pSearch").oninput = (e) => { S.q = e.target.value; shown = PAGE; draw(); };
  $("#pAnom").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    S.anom = b.dataset.v; $$("#pAnom button").forEach((x) => x.classList.toggle("on", x === b)); shown = PAGE; draw();
  };
  $("#pScope").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    S.scope = b.dataset.v; $$("#pScope button").forEach((x) => x.classList.toggle("on", x === b)); load();
  };
  $("#pSet").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    S.set = b.dataset.v; $$("#pSet button").forEach((x) => x.classList.toggle("on", x === b)); draw();
  };
  $("#pChips").onclick = (e) => {
    const c = e.target.closest(".chip"); if (!c) return;
    S.arch = c.dataset.k; shown = PAGE; draw();
  };
  $("#pBack").onclick = () => closeDrawer();
  if (S.p) { const [pid, season] = S.p.split(":"); openPlayer(pid, season); }
  await load();
}

async function load() {
  syncHash();
  const box = $("#pTable");
  if (!data || data.season !== S.season || data.scope !== S.scope) box.innerHTML = loading("Loading players…");
  try {
    const d = await api("players", { season: S.season, scope: S.scope });
    if (d.season !== S.season || d.scope !== S.scope) return; // a newer request won
    data = d;
  } catch (e) { box.innerHTML = errorBox(e); return; }
  draw();
}

function filtered(ignoreArch = false) {
  const q = norm(S.q.trim());
  return data.rows.filter((r) =>
    (ignoreArch || !S.arch || r.arch === S.arch) &&
    (!S.team || r.teams.includes(S.team)) &&
    (!S.anom || (r.anomaly && (S.anom !== "pos" || r.positive))) &&
    (!q || norm(r.player).includes(q)));
}

function groupN(r, k) {
  const key = S.scope === "season" ? `${r.arch}|${r.season}` : `${r.arch}|all`;
  return data.groups[key]?.[META.statIndex[k]] ?? 0;
}

function draw() {
  if (!data || !root?.isConnected) return;
  syncHash();

  // archetype chips (counts follow the other filters)
  const base = filtered(true);
  const counts = {};
  base.forEach((r) => (counts[r.arch] = (counts[r.arch] || 0) + 1));
  $("#pChips").innerHTML = `<button class="chip${!S.arch ? " on" : ""}" data-k="">All archetypes <span class="count">${base.length}</span></button>` +
    META.archetypes.map((a) => `<button class="chip${S.arch === a.key ? " on" : ""}" data-k="${a.key}" data-tip="${esc(a.description)}">
      ${archDot(a.key)}${esc(a.name)} <span class="count">${counts[a.key] || 0}</span></button>`).join("");

  const rows = filtered();
  $("#pArch").innerHTML = S.arch ? archCard(S.arch, rows) : "";

  // sort
  const dir = S.dir === "asc" ? 1 : -1;
  const key = S.sort;
  const val = (r) => key === "player" ? norm(r.player) : key === "arch" ? META.byKey[r.arch].slot
    : key === "unusual" ? r.unusual : key === "standing" ? r.standing : key === "season" ? r.season : r.v[META.statIndex[key]];
  rows.sort((a, b) => {
    const x = val(a), y = val(b);
    if (x === null || x === undefined) return 1;
    if (y === null || y === undefined) return -1;
    return (x < y ? -1 : x > y ? 1 : 0) * dir || b.v[0] - a.v[0];
  });

  const cols = COLSETS[S.set].cols;
  const th = (k, label, cls = "", tip = "") =>
    `<th class="sortable ${cls}${S.sort === k ? " sorted" + (S.dir === "asc" ? " asc" : "") : ""}" data-sort="${k}"${tip ? ` data-tip="${esc(tip)}"` : ""}>${label}</th>`;
  const peers = S.scope === "season" ? "same archetype, same season" : "same archetype, all seasons";
  const head = `<tr>${th("player", "Player", "l")}${S.season === "all" ? th("season", "Season", "l") : ""}${th("arch", "Archetype", "l")}${
    cols.map((k) => th(k, esc(stat(k).label), "", `Small number = rank among ${peers} (#1 = highest)`)).join("")}${
    th("unusual", "Unusual", "", "How atypical the player is for their archetype: 100 = furthest from the archetype's centre of all its player-seasons")}${
    th("standing", "Arch rank", "", `Overall standing among ${peers} (0-100): average percentile across PTS, REB, AST, STL, BLK, TOV (fewer is better), FG%, 3P%, FT%, TS%, USG%, PER, BPM and Win Shares`)}</tr>`;

  const body = rows.slice(0, shown).map((r) => {
    const sel = S.p === `${r.pid}:${r.season}` ? " sel" : "";
    const cells = cols.map((k) => {
      const i = META.statIndex[k], rk = r.r[i], n = groupN(r, k);
      return `<td>${fmtStat(r.v[i], stat(k).fmt)}${rk ? `<span class="rk${rk <= 3 ? " top" : ""}">#${rk}/${n}</span>` : `<span class="rk">&nbsp;</span>`}</td>`;
    }).join("");
    return `<tr data-p="${r.pid}:${r.season}" class="${sel}">
      <td class="l"><span class="player">${esc(r.player)}</span>${r.anomaly ? ` <span class="badge anom" data-tip="Unusual score 93+: far from the centre of their archetype">anomaly</span>` : ""}
        <span class="sub">${esc(r.teams.join(" / "))} · ${esc(r.pos)} · ${r.age ?? ""}</span></td>
      ${S.season === "all" ? `<td class="l">${fullSeason(r.season)}</td>` : ""}
      <td class="l">${archPill(r.arch)}</td>${cells}
      <td><span class="unusual-cell" data-tip="${esc(`More atypical than ${Math.round(r.unusual)}% of ${archName(r.arch)}s. Next closest archetype: ${archName(r.second)}`)}">
        ${Math.round(r.unusual)}<span class="mini-meter"><i style="width:${r.unusual}%"></i></span></span></td>
      <td><span class="unusual-cell" data-tip="${esc(`Better overall than ${Math.round(r.standing ?? 0)}% of ${archName(r.arch)}s (${peers})`)}">
        ${r.standing === null ? "–" : Math.round(r.standing)}<span class="mini-meter rank"><i style="width:${r.standing ?? 0}%"></i></span></span></td></tr>`;
  }).join("");

  $("#pTable").innerHTML = rows.length ? `
    <div class="table-wrap"><table class="data"><thead>${head}</thead><tbody>${body}</tbody></table>
      <div class="more"><span>Showing ${Math.min(shown, rows.length)} of ${rows.length.toLocaleString()}</span>
        ${shown < rows.length ? `<button class="btn" id="pMore">Show ${Math.min(PAGE * 2, rows.length - shown)} more</button>
          <button class="btn" id="pAll">Show all</button>` : ""}</div></div>
    <p class="table-note">Ranks are among ${peers}; #1 = highest value (for TOV/G that means most turnovers).
      3P% needs ${META.model.min_3pa}+ attempts and FT% ${META.model.min_fta}+ to be ranked.</p>`
    : `<div class="card empty">No players match these filters.</div>`;

  $("#pTable thead")?.addEventListener("click", (e) => {
    const t = e.target.closest("th[data-sort]"); if (!t) return;
    const k = t.dataset.sort;
    if (S.sort === k) S.dir = S.dir === "desc" ? "asc" : "desc";
    else { S.sort = k; S.dir = k === "player" || k === "arch" ? "asc" : "desc"; }
    draw();
  });
  $("#pTable tbody")?.addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-p]"); if (!tr) return;
    const [pid, season] = tr.dataset.p.split(":");
    openPlayer(pid, season);
  });
  $("#pMore") && ($("#pMore").onclick = () => { shown += PAGE * 2; draw(); });
  $("#pAll") && ($("#pAll").onclick = () => { shown = rows.length; draw(); });
}

function archCard(k, rows) {
  const a = META.byKey[k];
  const mean = (key) => {
    const i = META.statIndex[key], xs = rows.map((r) => r.v[i]).filter((x) => x !== null);
    return xs.length ? (xs.reduce((s, x) => s + x, 0) / xs.length) : null;
  };
  const sig = [["pts", "PTS/G"], ["trb", "REB/G"], ["ast", "AST/G"], ["fg3a", "3PA/G"], ["usg", "USG%"], ["ts", "TS%"]];
  return `<div class="card arch-card" style="--c:${archColor(k)}">
    <div><span class="dot" style="--c:${archColor(k)};width:14px;height:14px;margin-top:5px"></span></div>
    <div><div class="name">${esc(a.name)}</div><div class="muted small">${esc(a.description)}</div>
      <div class="muted small" style="margin-top:6px">Best seasons by VORP: ${a.examples.slice(0, 4).map((e) =>
        `<a href="#/players?season=${e.season}&arch=${k}&p=${e.pid}:${e.season}">${esc(e.player)} '${e.season.slice(3)}</a>`).join(", ")}</div></div>
    <div class="sig">${sig.map(([key, lab]) => `<div>${lab}<b>${fmtStat(mean(key), "1")}</b></div>`).join("")}
      <div>Players<b>${rows.length}</b></div></div>
  </div>`;
}

// ---------- drawer ----------

function closeDrawer(silent = false) {
  drawerReq++;
  $("#pDrawer")?.classList.remove("open");
  $("#pBack")?.classList.remove("open");
  $$("#pTable tr.sel").forEach((t) => t.classList.remove("sel"));
  if (!silent && S.p) { S.p = ""; syncHash(); }
}

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && $("#pDrawer")?.classList.contains("open")) closeDrawer();
});

async function openPlayer(pid, season, scope = null) {
  const id = ++drawerReq;
  S.p = `${pid}:${season}`;
  syncHash();
  $$("#pTable tr[data-p]").forEach((t) => t.classList.toggle("sel", t.dataset.p === S.p));
  const dr = $("#pDrawer");
  dr.classList.add("open");
  $("#pBack").classList.add("open");
  if (!dr.innerHTML || scope === null) dr.innerHTML = loading("Loading player…");
  let d;
  try { d = await api("player", { pid, season }); } catch (e) { if (id === drawerReq) dr.innerHTML = errorBox(e); return; }
  if (id !== drawerReq) return;
  drawPlayer(d, scope || S.scope);
  dr.scrollTop = 0;
}

function drawPlayer(d, scope) {
  const dr = $("#pDrawer");
  const a = META.byKey[d.arch], aname = a.name;
  const st = Object.fromEntries(d.stats.map((s) => [s.key, s]));
  const rk = (s) => scope === "season" ? [s.rank_season, s.n_season, s.pct_season] : [s.rank_all, s.n_all, s.pct_all];
  const peersLabel = scope === "season" ? `${aname}s in ${fullSeason(d.season)}` : `${aname}s, all seasons`;
  const hybrid = d.hybrid >= 0.9;

  const kpi = (k) => {
    const s = st[k], [r, n] = rk(s);
    return `<div class="kpi"><div class="k">${esc(stat(k).label)}</div><div class="v">${fmtStat(s.value, stat(k).fmt)}</div>
      <div class="s">${r ? `#${r} of ${n}` : "not ranked"}</div></div>`;
  };

  const prow = (s) => {
    const def = stat(s.key), [r, n, p] = rk(s);
    const stand = d.standouts.includes(s.key);
    const tip = s.value === null ? "Not ranked (too few attempts)" :
      `${def.label} ${fmtStat(s.value, def.fmt)} · ${ordinal(Math.round(p ?? 0))} percentile among ${peersLabel}` +
      ` · median ${aname} this season: ${fmtStat(s.peer_median, def.fmt)}` +
      (s.z !== null ? ` · ${s.z > 0 ? "+" : ""}${s.z.toFixed(1)} SD vs same-season ${aname}s` : "") +
      (s.pct_league !== null ? ` · ${ordinal(Math.round(s.pct_league))} percentile in the whole league` : "");
    return `<div class="prow${stand ? " standout" : ""}" data-tip="${esc(tip)}">
      <span class="lab">${esc(def.label)}</span><span class="val">${fmtStat(s.value, def.fmt)}</span>
      <span class="ptrack" style="--c:${archColor(d.arch)}"><span class="mid"></span>${p !== null && s.value !== null ?
        `<span class="fill" style="width:${p}%"></span><span class="pt" style="left:${p}%"></span>` : ""}</span>
      <span class="rank">${r ? `#${r} / ${n}` : "–"}</span></div>`;
  };

  const resShares = META.archetypes.map((x) => d.resemblance.find((r) => r.arch === x.key)?.share || 0);
  const top3 = d.resemblance.slice(0, 3);

  dr.innerHTML = `
    <button class="btn close" id="pClose" aria-label="Close">✕</button>
    <div class="p-head">
      <h2>${esc(d.player)}</h2>
      <div class="line">${fullSeason(d.season)} · ${esc(d.teams.join(" / "))} · ${esc(d.pos)} · age ${d.age ?? "–"}</div>
      <div class="p-tags">${archPill(d.arch, "lg")}
        ${d.anomaly ? `<span class="badge anom" data-tip="${esc("Unusual score 93+ for their archetype. Standout stats vs archetype peers (z): " + (d.anomaly_why || ""))}">Archetype anomaly</span>` : ""}
        ${hybrid ? `<span class="badge warn" data-tip="Almost as close to ${esc(archName(d.second))} as to ${esc(aname)}">Hybrid: ${esc(archName(d.second))}</span>` : ""}
      </div>
    </div>

    <section class="card">
      <h3>How good for a ${esc(aname)}?</h3>
      <div style="display:flex;align-items:baseline;gap:10px"><b style="font-size:1.6rem" class="num">${Math.round(d.standing_season)}</b>
        <span class="muted">better overall than ${Math.round(d.standing_season)}% of the ${d.peers_season} ${esc(aname)}s this season
          (${Math.round(d.standing_all)}% of all ${d.peers_all.toLocaleString()} seasons)</span></div>
      <div class="meter rank"><i style="width:${d.standing_season}%"></i></div>
      <div class="meter-scale"><span>bottom of the group</span><span>top of the group</span></div>
      <p class="explain">Arch rank: the average of the player's percentiles vs same-archetype peers in PTS, REB, AST, STL,
        BLK, TOV (fewer is better), FG%, 3P%, FT%, TS%, USG%, PER, BPM and Win Shares, ranked again within the group.</p>
    </section>

    <section class="card">
      <h3>How unusual for a ${esc(aname)}?</h3>
      <div style="display:flex;align-items:baseline;gap:10px"><b style="font-size:1.6rem" class="num">${Math.round(d.unusual)}</b>
        <span class="muted">more atypical than ${Math.round(d.unusual)}% of the ${d.peers_all.toLocaleString()} ${esc(aname)} seasons</span></div>
      <div class="meter"><i style="width:${d.unusual}%"></i></div>
      <div class="meter-scale"><span>textbook ${esc(aname)}</span><span>outlier</span></div>
      <p class="explain">Distance from the ${esc(aname)} cluster centre in the model's style space (shot profile, usage,
        playmaking, rebounding, defence; each season standardised). Next closest archetype: <b>${esc(archName(d.second))}</b>.</p>
      <div style="margin-top:12px">
        <div class="small muted" style="margin-bottom:6px">Resemblance to each archetype</div>
        ${stackBar(resShares, { title: "Resemblance" })}
        <div class="legend">${top3.map((x) => `<span>${archDot(x.arch)}${esc(archName(x.arch))} ${Math.round(x.share * 100)}%</span>`).join("")}</div>
      </div>
    </section>

    <section>
      <div class="kpis">${["mp", "pts", "ts", "bpm"].map(kpi).join("")}</div>
    </section>

    <section class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px">
        <h3 style="margin:0">Rank among ${esc(aname)}s</h3>
        <div class="seg" id="dScope">
          <button data-v="season" class="${scope === "season" ? "on" : ""}">${fullSeason(d.season)} (${d.peers_season})</button>
          <button data-v="all" class="${scope === "all" ? "on" : ""}">All seasons (${d.peers_all})</button>
        </div>
      </div>
      <p class="explain" style="margin:0 0 6px">Dot = percentile among ${esc(peersLabel)}; the centre line is the median.
        ★ marks the stats where this player is furthest from a typical same-season ${esc(aname)}. Hover a row for details.</p>
      ${d.stats.map(prow).join("")}
    </section>

    <section class="card">
      <h3>Plays most like</h3>
      <div class="list">${d.comps.map((c) => `<button class="li" data-p="${c.pid}:${c.season}">
        <span><b>${esc(c.player)}</b> <span class="muted small">${fullSeason(c.season)} · ${esc(c.teams.join("/"))}</span></span>
        ${archPill(c.arch)}</button>`).join("")}</div>
      <p class="explain">Nearest player-seasons in the same style space (one season per player).</p>
    </section>

    <section class="card">
      <h3>Career path</h3>
      <div class="timeline">${d.career.map((c) => `<button class="tl${c.season === d.season ? " cur" : ""}" style="--c:${archColor(c.arch)}"
        data-p="${d.pid}:${c.season}" data-tip="${esc(`${fullSeason(c.season)} · ${archName(c.arch)} · ${c.mp} min · BPM ${c.bpm} · unusual ${Math.round(c.unusual)}`)}">
        <b>${fullSeason(c.season)}</b><span class="muted">${esc(c.teams.join("/"))}</span><span>${esc(archName(c.arch))}</span></button>`).join("")}</div>
      <p class="explain">Seasons under 500 minutes aren't labelled.</p>
    </section>`;

  $("#pClose").onclick = () => closeDrawer();
  $("#dScope").onclick = (e) => { const b = e.target.closest("button"); if (b) drawPlayer(d, b.dataset.v); };
  dr.querySelectorAll("[data-p]").forEach((b) => (b.onclick = () => {
    const [pid, season] = b.dataset.p.split(":");
    openPlayer(pid, season, scope);
  }));
}

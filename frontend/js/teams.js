// Teams: which past team-seasons a team most resembles, by roster archetype mix, playing style, or both.
import {
  $, $$, esc, api, META, setHash, fullSeason, archName, archColor, archDot, pct0, record, simText,
  stackBar, archLegend, loading, errorBox, seasonOptions,
} from "./lib.js";

const TIP = "Minutes-weighted average of the players' Arch rank (overall standing among their archetype that season, 0-100; 500+ minute players). Small number = rank among that season's teams";

const BASES = {
  blend: { label: "Both", tip: "Average of roster mix and playing style" },
  mix: { label: "Roster mix", tip: "Share of team minutes and of team plays used by each archetype" },
  style: { label: "Playing style", tip: "Minutes-weighted average of the players' style profiles (shot diet, usage, passing, rebounding, defence)" },
};
const POOLS = {
  past: "Earlier seasons",
  all: "Any season",
  winners: "Contenders (60%+ or champion)",
  champions: "Champions only",
};

let S = {}, root = null, req = 0, LEAGUE = null;
const archAgg = (t) => t.arch_agg === null ? "–" : `${Math.round(t.arch_agg)}`;
const archAggRank = (t) => t.arch_agg_rank ? `#${t.arch_agg_rank}/${t.n_season}` : "";

function readState(q) {
  return {
    season: META.seasons.includes(q.season) ? q.season : META.default_season,
    team: META.teams.some((t) => t.code === q.team) ? q.team : "",
    basis: BASES[q.basis] ? q.basis : "blend",
    pool: POOLS[q.pool] ? q.pool : "past",
    other: q.other === "1",
    cmp: Math.max(0, parseInt(q.cmp || "0", 10) || 0),
    lsort: q.lsort === "arch" ? "arch" : "record",
  };
}
function syncHash() {
  setHash("teams", { season: S.season, team: S.team, basis: S.basis === "blend" ? "" : S.basis,
    pool: S.pool === "past" ? "" : S.pool, other: S.other ? "1" : "", cmp: S.cmp ? String(S.cmp) : "",
    lsort: S.lsort === "arch" ? "arch" : "" });
}

export function unmount() {}

export async function render(el, { q }) {
  root = el;
  S = readState(q);
  el.innerHTML = `
    <div class="page-head"><div>
      <h1>Teams</h1>
      <p>Which past team does a team remind you of most? Each team-season is described by how its minutes and plays
        are split across the eight archetypes (roster mix) and by the average style of the players on the floor
        (playing style). The closest teams are listed with a similarity percentile: 99 means the two teams are more
        alike than 99% of all team pairs since 2013-14.</p>
    </div></div>
    <div class="filters">
      <label class="field">Season <select id="tSeason">${seasonOptions(META.seasons, S.season)}</select></label>
      <label class="field">Team <select id="tTeam">${META.teams.map((t) =>
        `<option value="${t.code}"${t.code === S.team ? " selected" : ""}>${esc(t.name)}</option>`).join("")}</select></label>
      <div class="field">Compare by <div class="seg" id="tBasis">${Object.entries(BASES).map(([k, v]) =>
        `<button data-v="${k}" class="${S.basis === k ? "on" : ""}" data-tip="${esc(v.tip)}">${v.label}</button>`).join("")}</div></div>
      <label class="field">Match against <select id="tPool">${Object.entries(POOLS).map(([k, v]) =>
        `<option value="${k}"${S.pool === k ? " selected" : ""}>${v}</option>`).join("")}</select></label>
      <label class="check"><input type="checkbox" id="tOther"${S.other ? " checked" : ""}> Other franchises only</label>
    </div>
    <div id="tMain">${loading("Comparing teams…")}</div>
    <section style="margin-top:28px">
      <div style="display:flex;justify-content:space-between;align-items:end;gap:12px;flex-wrap:wrap;margin-bottom:10px">
        <div><h2 style="margin:0" id="tLeagueTitle"></h2>
          <p class="muted small" style="margin:2px 0 0">Click a team to compare it above. Uses the "Compare by" setting.</p></div>
      </div>
      <div id="tLeague">${loading()}</div>
    </section>`;

  $("#tSeason").onchange = (e) => { S.season = e.target.value; S.cmp = 0; loadAll(); };
  $("#tTeam").onchange = (e) => { S.team = e.target.value; S.cmp = 0; loadTeam(); };
  $("#tPool").onchange = (e) => { S.pool = e.target.value; S.cmp = 0; loadTeam(); };
  $("#tOther").onchange = (e) => { S.other = e.target.checked; S.cmp = 0; loadTeam(); };
  $("#tBasis").onclick = (e) => {
    const b = e.target.closest("button"); if (!b) return;
    S.basis = b.dataset.v; S.cmp = 0; $$("#tBasis button").forEach((x) => x.classList.toggle("on", x === b)); loadAll();
  };
  await loadAll();
}

async function loadAll() {
  $("#tLeagueTitle").textContent = `Every ${fullSeason(S.season)} team's closest match`;
  $("#tLeague").innerHTML = loading();
  let league;
  try { league = await api("teams", { season: S.season, basis: S.basis }); }
  catch (e) { $("#tLeague").innerHTML = errorBox(e); return; }
  if (!root?.isConnected) return;
  if (!S.team) { S.team = league.teams[0].code; $("#tTeam").value = S.team; } // default: best record
  LEAGUE = league;
  drawLeague(league);
  loadTeam();
}

async function loadTeam() {
  syncHash();
  const id = ++req;
  $$("#tLeague tr[data-team]").forEach((t) => t.classList.toggle("sel", t.dataset.team === S.team));
  $("#tMain").innerHTML = loading("Comparing teams…");
  let d;
  try { d = await api("team", { team: S.team, season: S.season, basis: S.basis, pool: S.pool, other: S.other ? "1" : "" }); }
  catch (e) { if (id === req) $("#tMain").innerHTML = errorBox(e); return; }
  if (id !== req || !root?.isConnected) return;
  drawTeam(d);
}

const teamLabel = (t) => `${esc(t.name)} <span class="muted">${fullSeason(t.season)}</span>`;
const badges = (t) => (t.champion ? `<span class="badge champ">🏆 Champion</span>` : t.contender ? `<span class="badge cont">Contender</span>` : "");

function rosterList(t) {
  return `<div>${t.roster.map((p) => `<div class="roster-li">
      <span class="who">${archDot(p.arch)}${p.has_profile
        ? `<a href="#/players?season=${t.season}&p=${p.pid}:${t.season}" data-tip="${esc(archName(p.arch))}">${esc(p.player)}</a>`
        : `<span data-tip="Under 500 minutes, not labelled">${esc(p.player)}</span>`}</span>
      <span class="muted small num">${Math.round(p.mp).toLocaleString()} min · ${pct0(p.usg_share)} plays${
        p.standing !== null ? ` · <span data-tip="Arch rank: overall standing among ${esc(archName(p.arch))}s that season">AR ${Math.round(p.standing)}</span>` : ""}</span></div>`).join("")}</div>`;
}

function drawTeam(d) {
  const t = d.team, ms = d.matches;
  if (S.cmp >= ms.length) S.cmp = 0;
  const m = ms[S.cmp];

  const matchesHTML = ms.length ? ms.map((x, i) => `
    <button class="match${i === S.cmp ? " on" : ""}" data-i="${i}">
      <span class="n">${i + 1}</span>
      <span><span class="t">${teamLabel(x)}</span> ${badges(x)}
        <span class="muted small" style="display:block">${record(x)} · team BPM ${x.team_bpm?.toFixed(2) ?? "–"}</span></span>
      <span class="simscore" data-tip="${esc(`Roster mix ${simText(x.sim_mix)} · Playing style ${simText(x.sim_style)}`)}"><b>${simText(x.similarity)}</b><span>similarity</span></span>
      ${stackBar(x.mix_minutes, { title: `${x.code} ${x.season} minutes` })}
    </button>`).join("") : `<div class="card empty">No team-seasons in this pool${S.pool === "past" && S.season === META.seasons.at(-1) ? " (this is the first season in the data)" : ""}.</div>`;

  $("#tMain").innerHTML = `
    <div class="cols two">
      <div class="card">
        <div class="team-hero"><h2>${esc(t.name)}</h2><span class="muted">${fullSeason(t.season)}</span>${badges(t)}</div>
        <div class="stat-row">
          <div>Record<b>${record(t) || "–"}</b></div>
          <div data-tip="Minutes-weighted Box Plus/Minus of the roster">Team BPM<b>${t.team_bpm?.toFixed(2) ?? "–"}</b></div>
          <div data-tip="Share of the team's plays used by its #1 option">Top option<b>${pct0(t.top_usage)}</b></div>
          <div data-tip="Players with 8%+ of team minutes (about 20 a game)">Rotation<b>${t.n_rotation}</b></div>
          <div data-tip="${esc(TIP)}">Arch rank<b>${archAgg(t)} <span class="muted small">${archAggRank(t)}</span></b></div>
        </div>
        <h3>Minutes by archetype</h3>
        ${stackBar(t.mix_minutes, { tall: true, title: "Minutes" })}
        <h3 style="margin-top:14px">Plays used by archetype</h3>
        ${stackBar(t.mix_usage, { tall: true, title: "Plays" })}
        ${archLegend()}
        <h3 style="margin-top:18px">Top 10 by minutes</h3>
        ${rosterList(t)}
      </div>
      <div>
        <div class="card">
          <h3>Most similar: ${esc(POOLS[S.pool].toLowerCase())}${S.other ? ", other franchises" : ""} · ${esc(BASES[S.basis].label.toLowerCase())}</h3>
          ${m ? `<p style="margin:0 0 12px">${esc(t.name)} ${fullSeason(t.season)} looks most like <b>${esc(m.name)} ${fullSeason(m.season)}</b>
            ${m.champion ? "(champions)" : m.contender ? `(${record(m)}, a contender)` : `(${record(m)})`}.</p>` : ""}
          <div id="tMatches">${matchesHTML}</div>
        </div>
      </div>
    </div>
    ${m ? compareHTML(t, m) : ""}`;

  $("#tMatches").onclick = (e) => {
    const b = e.target.closest(".match"); if (!b) return;
    S.cmp = +b.dataset.i; syncHash(); drawTeam(d);
    document.getElementById("tCompare")?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
}

function compareHTML(t, m) {
  const max = Math.max(0.01, ...t.mix_minutes, ...m.mix_minutes, ...t.mix_usage, ...m.mix_usage);
  const row = (a, i, which) => {
    const x = t[which][i], y = m[which][i];
    return `<div class="cmp-row" style="--c:${archColor(a.key)}">
      <span>${archDot(a.key)} ${esc(a.name)}</span>
      <span class="bars">
        <span class="bar" style="width:${(x / max) * 100}%" data-tip="${esc(`${t.code} ${t.season}: ${pct0(x)}`)}"></span>
        <span class="bar b" style="width:${(y / max) * 100}%" data-tip="${esc(`${m.code} ${m.season}: ${pct0(y)}`)}"></span>
      </span>
      <span class="vals"><b>${pct0(x)}</b> vs ${pct0(y)}</span></div>`;
  };
  const legend = `<div class="legend" style="margin:0 0 6px"><span><span class="solid"></span>${esc(t.code)} ${fullSeason(t.season)}</span>
    <span><span class="hollow"></span>${esc(m.code)} ${fullSeason(m.season)}</span></div>`;
  const kv = (label, a, b) => `<div class="cmp-row" style="grid-template-columns:150px 1fr 1fr"><span class="muted">${label}</span>
    <span class="num"><b>${a}</b></span><span class="num">${b}</span></div>`;
  return `
    <section class="card" id="tCompare" style="margin-top:16px">
      <div class="team-hero" style="margin-bottom:10px"><h2 style="font-size:1.15rem">${teamLabel(t)} <span class="muted">vs</span> ${teamLabel(m)}</h2>
        <span class="badge info">similarity ${simText(m.similarity)} · mix ${simText(m.sim_mix)} · style ${simText(m.sim_style)}</span></div>
      <div class="cols" style="grid-template-columns:repeat(auto-fit,minmax(340px,1fr))">
        <div><h3>Minutes share</h3>${legend}${META.archetypes.map((a, i) => row(a, i, "mix_minutes")).join("")}</div>
        <div><h3>Plays used</h3>${legend}${META.archetypes.map((a, i) => row(a, i, "mix_usage")).join("")}</div>
      </div>
      <div style="margin-top:16px">
        <h3>Results</h3>
        ${kv("", `${esc(t.code)} ${fullSeason(t.season)}`, `${esc(m.code)} ${fullSeason(m.season)}`)}
        ${kv("Record", record(t) || "–", record(m) || "–")}
        ${kv("Team BPM", t.team_bpm?.toFixed(2) ?? "–", m.team_bpm?.toFixed(2) ?? "–")}
        ${kv("Top option's plays", pct0(t.top_usage), pct0(m.top_usage))}
        ${kv("Rotation players", t.n_rotation, m.n_rotation)}
        ${kv("Arch rank", `${archAgg(t)} <span class="muted small">${archAggRank(t)}</span>`, `${archAgg(m)} <span class="muted small">${archAggRank(m)}</span>`)}
        ${kv("Outcome", t.champion ? "Champion" : t.contender ? "Contender" : "–", m.champion ? "Champion" : m.contender ? "Contender" : "–")}
      </div>
      <div class="rosters" style="margin-top:16px">
        <div><h3>${esc(t.name)} ${fullSeason(t.season)}</h3>${rosterList(t)}</div>
        <div><h3>${esc(m.name)} ${fullSeason(m.season)}</h3>${rosterList(m)}</div>
      </div>
    </section>`;
}

function drawLeague(L) {
  const teams = S.lsort === "arch"
    ? [...L.teams].sort((a, b) => (b.arch_agg ?? -1) - (a.arch_agg ?? -1))
    : L.teams;  // API order: best win %
  const cell = (b) => `<span><b>${esc(b.code)}</b> ${fullSeason(b.season)} ${b.champion ? "🏆" : ""}
    <span class="muted small">${b.wins !== null ? `${b.wins}–${b.losses}` : ""}</span></span>
    <span class="rk">similarity ${simText(b.similarity)}</span>`;
  $("#tLeague").innerHTML = `<div class="table-wrap"><table class="data league">
    <thead><tr><th class="l">Team</th>
      <th class="sortable${S.lsort === "record" ? " sorted" : ""}" data-lsort="record" data-tip="Sort by win %">Record</th>
      <th class="sortable${S.lsort === "arch" ? " sorted" : ""}" data-lsort="arch" data-tip="${esc(TIP)}. Click to sort">Arch rank</th>
      <th class="l" style="width:28%">Minutes by archetype</th>
      <th class="l" data-tip="Closest team from an earlier season (any team)">Closest earlier team</th>
      <th class="l" data-tip="Closest earlier champion">Closest earlier champion</th></tr></thead>
    <tbody>${teams.map((t) => `<tr data-team="${t.code}" class="${t.code === S.team ? "sel" : ""}">
      <td class="l"><b>${esc(t.name)}</b> ${t.champion ? `<span class="badge champ">🏆</span>` : ""}</td>
      <td>${record(t)}</td>
      <td>${archAgg(t)}<span class="rk${t.arch_agg_rank && t.arch_agg_rank <= 3 ? " top" : ""}">${archAggRank(t)}</span></td>
      <td class="l">${stackBar(t.mix_minutes, { title: `${t.code} minutes` })}</td>
      <td class="l">${cell(t.best)}</td>
      <td class="l">${cell(t.best_champion)}</td></tr>`).join("")}</tbody></table></div>
    ${archLegend()}`;
  $("#tLeague thead").onclick = (e) => {
    const th = e.target.closest("th[data-lsort]"); if (!th) return;
    S.lsort = th.dataset.lsort; syncHash(); drawLeague(LEAGUE);
  };
  $("#tLeague tbody").onclick = (e) => {
    const tr = e.target.closest("tr[data-team]"); if (!tr) return;
    S.team = tr.dataset.team; S.cmp = 0; $("#tTeam").value = S.team; loadTeam();
    root.scrollIntoView({ behavior: "smooth" }); window.scrollTo({ top: 0, behavior: "smooth" });
  };
}

// Presentation: the notebooks' charts in talk order (built by backend/build.py). ← / → step through analyses.
import { $, $$, esc, api, setHash, fullSeason, loading } from "./lib.js";

const SCOPE_TAG = { fixed: "", all: "all seasons", season: "season", team: "team" };
let nav = null, state = {}, reqId = 0, root = null;

export function unmount() {
  document.removeEventListener("keydown", onKey);
  $("#lightbox")?.remove();
}

export async function render(el, { sub, q }) {
  root = el;
  document.removeEventListener("keydown", onKey);
  document.addEventListener("keydown", onKey);
  el.innerHTML = loading("Loading analyses…");
  try { nav = nav || await api("nav"); } catch (e) { el.innerHTML = `<div class="status err">${esc(e.message)}</div>`; return; }
  if (!nav.analyses.length) { el.innerHTML = `<div class="status">No analyses configured.</div>`; return; }

  state = {
    id: nav.analyses.some((a) => a.id === sub) ? sub : nav.analyses[0].id,
    season: nav.seasons.includes(q.season) ? q.season : nav.default_season,
    team: nav.teams.some((t) => t.code === q.team) ? q.team : nav.teams[0].code,
  };

  let side = "", chapter = null;
  for (const a of nav.analyses) {
    if (a.chapter !== chapter) { chapter = a.chapter; side += `<div class="chapter">${esc(chapter)}</div>`; }
    side += `<button data-id="${a.id}">${esc(a.title)}<span class="tag">${SCOPE_TAG[a.scope] || ""}</span></button>`;
  }
  el.innerHTML = `<div class="present">
    <nav id="prNav" aria-label="Analyses">${side}<div class="hint">← / → to move between analyses</div></nav>
    <div>
      <div class="crumb" id="prCrumb"></div>
      <h1 id="prTitle"></h1>
      <div class="filters" id="prControls" hidden style="margin:14px 0 6px">
        <label class="field" id="prTeamWrap">Team <select id="prTeam">${nav.teams.map((t) =>
          `<option value="${t.code}">${esc(t.name)}</option>`).join("")}</select></label>
        <label class="field">Season <select id="prSeason">${nav.seasons.map((s) =>
          `<option value="${s}">${fullSeason(s)}</option>`).join("")}</select></label>
      </div>
      <div class="meta" id="prMeta"></div>
      <div id="prContent"></div>
      <div class="pager" id="prPager"></div>
    </div></div>`;
  if (!$("#lightbox")) {
    document.body.insertAdjacentHTML("beforeend", `<div id="lightbox"><img alt=""></div>`);
    $("#lightbox").onclick = () => $("#lightbox").classList.remove("open");
  }
  $("#prNav").onclick = (e) => { const b = e.target.closest("button"); if (b) go({ id: b.dataset.id }); };
  $("#prTeam").onchange = () => go({ team: $("#prTeam").value });
  $("#prSeason").onchange = () => go({ season: $("#prSeason").value });
  $("#prContent").onclick = (e) => {
    if (e.target.tagName === "IMG") { $("#lightbox img").src = e.target.src; $("#lightbox").classList.add("open"); }
  };
  $("#prPager").onclick = (e) => { const b = e.target.closest("button[data-step]"); if (b) step(+b.dataset.step); };
  draw();
}

function go(patch) { Object.assign(state, patch); draw(); }

function step(dir) {
  const i = nav.analyses.findIndex((a) => a.id === state.id) + dir;
  if (i >= 0 && i < nav.analyses.length) { go({ id: nav.analyses[i].id }); window.scrollTo(0, 0); }
}

function onKey(e) {
  if (e.key === "Escape") return $("#lightbox")?.classList.remove("open");
  if (["SELECT", "INPUT", "TEXTAREA"].includes(e.target.tagName) || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "ArrowRight") step(1);
  if (e.key === "ArrowLeft") step(-1);
}

async function draw() {
  if (!root?.isConnected) return;
  const a = nav.analyses.find((x) => x.id === state.id), id = ++reqId;
  const usesSeason = a.scope === "season" || a.scope === "team", usesTeam = a.scope === "team";
  setHash("present", { season: state.season, team: usesTeam ? state.team : "" }, a.id);

  $$("#prNav button").forEach((b) => b.classList.toggle("active", b.dataset.id === a.id));
  $("#prCrumb").textContent = a.chapter;
  $("#prTitle").textContent = a.title;
  $("#prControls").hidden = !usesSeason;
  $("#prTeamWrap").hidden = !usesTeam;
  $("#prTeam").value = state.team;
  $("#prSeason").value = state.season;
  $("#prMeta").innerHTML = "";
  const i = nav.analyses.findIndex((x) => x.id === state.id), p = nav.analyses[i - 1], n = nav.analyses[i + 1];
  $("#prPager").innerHTML = (p ? `<button data-step="-1"><small>← Previous</small>${esc(p.title)}</button>` : "<span></span>")
    + (n ? `<button data-step="1"><small>Next →</small>${esc(n.title)}</button>` : "");
  $("#prContent").innerHTML = loading("Loading charts…");

  const params = { id: a.id, ...(usesSeason && { season: state.season }), ...(usesTeam && { team: state.team }) };
  let m;
  try { m = await api("analysis", params); }
  catch (e) {
    if (id === reqId) $("#prContent").innerHTML = `<div class="status">Couldn't load this analysis: ${esc(e.message)}</div>`;
    return;
  }
  if (id !== reqId) return;

  const scope = {
    fixed: `<span class="badge warn" title="This notebook doesn't define SEASON, so it uses its own built-in data">Fixed data · not season-aware</span>`,
    all: `<span class="badge cont">All seasons</span>`,
    season: `<span class="badge cont">League · ${fullSeason(m.season)}</span>`,
    team: `<span class="badge cont">${esc(m.team_name)} · ${fullSeason(m.season)}</span>`,
  }[m.scope];
  const errs = m.errors.length
    ? `<span class="badge anom" title="${esc(m.errors.map((e) => `cell ${e.cell}: ${e.error}`).join("\n"))}">${m.errors.length} cell error${m.errors.length > 1 ? "s" : ""}</span>` : "";
  $("#prMeta").innerHTML = `${scope}${errs}<code>${esc(m.notebook)}</code>`;

  $("#prContent").innerHTML = m.groups.length ? m.groups.map((g) => `
    ${g.heading && g.heading !== a.title ? `<h2>${esc(g.heading)}</h2>` : ""}
    <div class="grid">${g.items.map((it) => it.type === "text"
      ? `<pre class="out">${esc(it.text)}</pre>`
      : `<figure><img src="${it.src}" alt="${esc(it.caption || g.heading || a.title)}" loading="lazy">
        ${it.caption ? `<figcaption>${esc(it.caption)}</figcaption>` : ""}</figure>`).join("")}</div>`).join("")
    : `<p class="empty">This notebook didn't produce any charts.</p>`;
}

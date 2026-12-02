// Shared helpers: DOM, formatting, API cache, archetype colours, tooltip.

export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const fullSeason = (s) => (s === "all" ? "All seasons" : "20" + s); // "18-19" -> "2018-19"

// ---------- URL state ----------
export function parseHash(views = ["players", "teams", "present"]) {
  const [path, qs] = location.hash.replace(/^#\/?/, "").split("?");
  const [view, ...rest] = path.split("/");
  return { view: views.includes(view) ? view : "players", sub: rest.join("/"), q: Object.fromEntries(new URLSearchParams(qs || "")) };
}

// Update the URL without re-rendering (views call this when their own state changes)
export function setHash(view, q = {}, sub = "") {
  const qs = new URLSearchParams(Object.entries(q).filter(([, v]) => v !== undefined && v !== null && v !== "" && v !== false));
  const h = `#/${view}${sub ? "/" + sub : ""}${qs.toString() ? "?" + qs : ""}`;
  if (location.hash !== h) history.replaceState(null, "", h);
}

// Navigate (pushes history, re-renders)
export function navigate(view, q = {}, sub = "") {
  const qs = new URLSearchParams(Object.entries(q).filter(([, v]) => v !== undefined && v !== null && v !== ""));
  location.hash = `#/${view}${sub ? "/" + sub : ""}${qs.toString() ? "?" + qs : ""}`;
}

// ---------- API (GET + in-memory cache) ----------
const cache = new Map();
export async function api(path, params = {}) {
  const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ""));
  const url = `/api/${path}${qs.toString() ? "?" + qs : ""}`;
  if (cache.has(url)) return cache.get(url);
  const p = fetch(url).then(async (r) => {
    const body = await r.json().catch(() => ({ error: r.statusText }));
    if (!r.ok) throw new Error(body.error || r.statusText);
    return body;
  });
  cache.set(url, p);
  p.catch(() => cache.delete(url));
  return p;
}

// ---------- metadata (set once by app.js) ----------
export const META = { archetypes: [], byKey: {}, stats: [], statIndex: {} };
export function setMeta(m) {
  Object.assign(META, m);
  META.byKey = Object.fromEntries(m.archetypes.map((a) => [a.key, a]));
  META.statIndex = Object.fromEntries(m.stats.map((s, i) => [s.key, i]));
}
export const archName = (k) => (k === "low" ? "Under 500 min" : META.byKey[k]?.name ?? k);
export const archColor = (k) => (META.byKey[k] ? `var(--a${META.byKey[k].slot})` : "var(--a-low)");
export const archPill = (k, cls = "") =>
  `<span class="pill ${cls}"><span class="dot" style="--c:${archColor(k)}"></span>${esc(archName(k))}</span>`;
export const archDot = (k) => `<span class="dot" style="--c:${archColor(k)}"></span>`;

// ---------- number formatting ----------
export function fmtStat(v, fmt) {
  if (v === null || v === undefined) return "–";
  if (fmt === "int") return Math.round(v).toLocaleString();
  if (fmt === "pct") return v.toFixed(1);
  return v.toFixed(1);
}
export const pct0 = (x) => (x === null || x === undefined ? "–" : `${Math.round(x * 100)}%`);
export const ordinal = (n) => {
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
};
export const record = (t) => (t.wins === null ? "" : `${t.wins}–${t.losses}`);
export const simText = (x) => (x === null ? "–" : Math.min(x, 99.9).toFixed(1));

// ---------- stacked archetype share bar ----------
// shares: array aligned with META.archetypes order; labelled via data-tip for hover
export function stackBar(shares, { tall = false, title = "" } = {}) {
  const total = shares.reduce((a, b) => a + (b || 0), 0);
  const segs = META.archetypes.map((a, i) => ({ a, v: shares[i] || 0 })).filter((s) => s.v > 0.004);
  const rest = Math.max(0, 1 - total);
  return `<div class="stack ${tall ? "tall" : ""}" role="img" aria-label="${esc(title || "Archetype share")}">${segs.map((s) =>
    `<i style="flex:${s.v};--c:var(--a${s.a.slot})" data-tip="${esc(`${title ? title + " · " : ""}${s.a.name}: ${pct0(s.v)}`)}"></i>`).join("")}${
    rest > 0.004 ? `<i style="flex:${rest};--c:var(--a-low)" data-tip="${esc(`${title ? title + " · " : ""}Under 500 min / other: ${pct0(rest)}`)}"></i>` : ""}</div>`;
}
export function archLegend(extraLow = true) {
  return `<div class="legend">${META.archetypes.map((a) => `<span>${archDot(a.key)}${esc(a.name)}</span>`).join("")}${
    extraLow ? `<span><span class="dot" style="--c:var(--a-low)"></span>Under 500 min</span>` : ""}</div>`;
}

// ---------- tooltip (any element with data-tip) ----------
export function initTooltip() {
  const tip = $("#tooltip");
  let cur = null;
  document.addEventListener("pointerover", (e) => {
    const el = e.target.closest("[data-tip]");
    if (!el) { tip.hidden = true; cur = null; return; }
    cur = el;
    tip.textContent = el.dataset.tip;
    tip.hidden = false;
  });
  document.addEventListener("pointermove", (e) => {
    if (!cur) return;
    const pad = 14, w = tip.offsetWidth, h = tip.offsetHeight;
    let x = e.clientX + pad, y = e.clientY + pad;
    if (x + w > innerWidth - 8) x = e.clientX - w - pad;
    if (y + h > innerHeight - 8) y = e.clientY - h - pad;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  });
  document.addEventListener("scroll", () => { tip.hidden = true; cur = null; }, true);
}

export const loading = (msg = "Loading…") => `<div class="status"><div class="spinner"></div>${esc(msg)}</div>`;
export const errorBox = (e) => `<div class="status err">Couldn't load: ${esc(e.message || e)}</div>`;

export function seasonOptions(seasons, selected, withAll = false) {
  return (withAll ? [`<option value="all"${selected === "all" ? " selected" : ""}>All seasons</option>`] : [])
    .concat(seasons.map((s) => `<option value="${s}"${s === selected ? " selected" : ""}>${fullSeason(s)}</option>`)).join("");
}

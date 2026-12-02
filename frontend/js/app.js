// Router: #/players?…  #/teams?…  #/present/<analysis>?…   Each view keeps its state in the URL.
import { $, $$, api, setMeta, initTooltip, errorBox, parseHash } from "./lib.js";
import * as players from "./players.js";
import * as teams from "./teams.js";
import * as present from "./presentation.js";

const VIEWS = { players, teams, present };
const VIEW_NAMES = Object.keys(VIEWS);
let current = null;

function route() {
  const { view, sub, q } = parseHash(VIEW_NAMES);
  $$("#tabs a").forEach((a) => a.classList.toggle("active", a.dataset.view === view));
  const el = $("#view");
  if (current && current !== VIEWS[view]) current.unmount?.();
  const fresh = current !== VIEWS[view];
  current = VIEWS[view];
  current.render(el, { sub, q, fresh });
}

function initTheme() {
  const saved = localStorage.getItem("theme");
  if (saved) document.documentElement.dataset.theme = saved;
  $("#themeToggle").onclick = () => {
    const dark = document.documentElement.dataset.theme
      ? document.documentElement.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = dark ? "light" : "dark";
    localStorage.setItem("theme", document.documentElement.dataset.theme);
  };
}

async function init() {
  initTheme();
  initTooltip();
  try {
    setMeta(await api("meta"));
  } catch (e) {
    $("#view").innerHTML = errorBox(e) + `<p class="status small">Is the backend running? <code>python backend/server.py</code></p>`;
    return;
  }
  addEventListener("hashchange", route);
  route();
}

init();

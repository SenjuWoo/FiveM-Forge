import { h, icon, keys } from "./kit/dom.js";
import { focusFirst, listen, onStep, post, start, t } from "./kit/nui.js";
import { empty, search, settingsForm, table, tabs, win } from "./kit/parts.js";
import { sound } from "./kit/sound.js";

const app = document.getElementById("app");
const { languages } = await start();

let me = 0;
let players = null; // null until the server has answered
let slots = 0;
let query = "";
let section = "players";

// A new section is one entry here: an icon and a function that returns its elements.
const SECTIONS = {
  players: { icon: "users", view: playersView },
  settings: { icon: "settings", view: () => settingsForm(languages, draw) },
};

// ---- players ---------------------------------------------------------------------------------------------------------

const count = h("span.k-chip.online");
let list; // the table, made again when the language changes
let shown;

function playersView() {
  list = table([
    { id: "id", label: t("column_id") },
    { id: "name", label: t("column_name"), show: (p) => h("span.who", null, p.name, p.id === me && h("span.k-chip", null, t("you"))) },
    { id: "ping", label: t("column_ping"), right: true, show: (p) => h(p.ping > 150 ? "span.is-bad" : p.ping > 90 ? "span.is-warn" : "span", null, `${p.ping} ms`) },
  ]);
  shown = h("div.k-scroll.roster");
  queueMicrotask(drawPlayers);
  return h("div.k-stack.players", null,
    h("div.k-line", null, search(t("search"), (value) => { query = value; drawPlayers(); }, query),
      h("button.k-btn", { type: "button", onclick: () => post("refresh") }, icon("refresh"), t("refresh"))),
    shown);
}

function drawPlayers() {
  const wanted = query.trim().toLowerCase();
  const found = (players ?? []).filter((p) => p.name.toLowerCase().includes(wanted) || String(p.id) === wanted);
  count.textContent = players ? `${players.length} / ${slots}` : "–";
  if (section !== "players") return;
  list.set(found, me);
  shown.replaceChildren(found.length ? list.element : players ? empty(t("nobody"), t("nobody_hint"), "user-search") : empty(t("loading"), "", "refresh"));
}

// ---- the window ------------------------------------------------------------------------------------------------------

const names = () => Object.entries(SECTIONS).map(([id, s]) => ({ id, label: t(id), icon: s.icon }));

function draw() {
  app.replaceChildren(win({
    title: t("title"), icon: "users-group", width: "62rem", height: "44rem", side: count,
    body: h("div.k-split", null, tabs(names(), section, show, true), h("div.k-pane.view", null, SECTIONS[section].view())),
    foot: keys(["Tab", t("move")], ["Enter", t("select")], ["PgDn", t("section")], ["Esc", t("close")]),
  }));
}

function show(id) {
  section = id;
  draw();
  app.querySelector("nav [aria-current]").focus();
}

onStep((step) => {
  const ids = Object.keys(SECTIONS);
  show(ids[(ids.indexOf(section) + step + ids.length) % ids.length]);
});

listen({
  open(data) {
    me = data.me;
    players = null;
    query = "";
    section = "players";
    app.hidden = false;
    draw();
    sound("open");
    (app.querySelector("input[type=search]") ?? focusFirst())?.focus?.();
  },
  players(data) {
    ({ players, slots } = data);
    drawPlayers();
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

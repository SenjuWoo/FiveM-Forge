import { h, icon, keys } from "./dom.js";
import { change, focusFirst, listen, onStep, post, settings, start, t } from "./nui.js";

const app = document.getElementById("app");
const { languages } = await start();

let me = 0;
let players = null; // null until the server has answered
let slots = 0;
let query = "";
let sort = { by: "id", up: true };
let section = "players";

// ---- players ---------------------------------------------------------------------------------------------------------

const count = h("div.tab-sign");
const rows = h("tbody");
const empty = h("div.empty");

function heading(by) {
  const cell = h("th", { scope: "col" }, h("button", { type: "button", onclick: () => {
    sort = { by, up: sort.by === by ? !sort.up : true };
    drawPlayers();
  } }, t(`column_${by}`), icon("arrow")));
  cell.dataset.by = by;
  return cell;
}
const headings = ["id", "name", "ping"].map(heading);
const table = h("table", null, h("thead", null, h("tr", null, headings)), rows);

function drawPlayers() {
  const wanted = query.trim().toLowerCase();
  const list = (players ?? []).filter((p) => p.name.toLowerCase().includes(wanted) || String(p.id) === wanted);
  list.sort((a, b) => (sort.by === "name" ? a.name.localeCompare(b.name) : a[sort.by] - b[sort.by]) * (sort.up ? 1 : -1));

  for (const cell of headings) {
    if (cell.dataset.by === sort.by) cell.setAttribute("aria-sort", sort.up ? "ascending" : "descending");
    else cell.removeAttribute("aria-sort");
  }
  rows.replaceChildren(...list.map((p) => h(p.id === me ? "tr.me" : "tr", null,
    h("td", null, p.id),
    h("td.who", { data: { you: t("you") } }, p.name),
    h(p.ping > 150 ? "td.slow" : "td", null, `${p.ping} ms`))));
  count.textContent = players ? `${players.length} / ${slots}` : "–";
  table.hidden = !list.length;
  empty.hidden = !!list.length;
  empty.replaceChildren(...(players ? [h("strong", null, t("nobody")), t("nobody_hint")] : [t("loading")]));
}

const search = h("input.input", { type: "search", placeholder: t("search"), "aria-label": t("search"), data: { first: "" }, oninput: (e) => {
  query = e.target.value;
  drawPlayers();
} });

const views = {
  players: () => [
    h("div.tools", null, search, h("button.btn", { type: "button", onclick: () => post("refresh") }, icon("refresh"), t("refresh"))),
    h("div.roster.scroll", null, table, empty),
  ],
  // ---- settings ------------------------------------------------------------------------------------------------------
  settings: () => {
    const shown = h("output", null, `${Math.round(settings.scale * 100)} %`);
    return [h("div.settings", null,
      h("label.field", null, h("span", null, t("scale"), shown),
        h("input.range", { type: "range", min: 0.8, max: 1.3, step: 0.05, value: settings.scale, "aria-label": t("scale"),
          oninput: (e) => (shown.textContent = `${Math.round(e.target.value * 100)} %`),
          onchange: (e) => change({ scale: Number(e.target.value) }) })),
      h("label.switch", null, h("span", null, t("calm"), h("br"), h("span.hint", null, t("calm_hint"))),
        h("input", { type: "checkbox", role: "switch", checked: settings.calm, onchange: (e) => change({ calm: e.target.checked }) })),
      h("label.field", null, t("language"),
        h("select.input", { onchange: (e) => change({ language: e.target.value }).then(draw) },
          languages.map((l) => h("option", { value: l.id, selected: l.id === settings.language }, l.label)))))];
  },
};

// ---- the window ------------------------------------------------------------------------------------------------------

function draw() {
  headings.forEach((cell) => (cell.querySelector("button").firstChild.data = t(`column_${cell.dataset.by}`)));
  search.placeholder = t("search");
  drawPlayers();
  app.replaceChildren(h("main.window", { role: "dialog", "aria-modal": "true", "aria-labelledby": "title" },
    h("header.sign", null, count, h("h1", { id: "title" }, t("title")),
      h("button.icon-btn.close", { type: "button", "aria-label": t("close"), onclick: () => post("close") }, icon("close"))),
    h("div.body", null,
      h("nav", null, Object.keys(views).map((id) => h("button", { type: "button", "aria-current": id === section && "page", onclick: () => show(id) }, t(id), icon("arrow")))),
      h("div.view", null, views[section]())),
    h("footer", null, keys(["Tab", t("move")], ["Enter", t("select")], ["PgDn", t("section")], ["Esc", t("close")]))));
}

function show(id) {
  section = id;
  draw();
  app.querySelector("nav [aria-current]").focus();
}

onStep((step) => {
  const ids = Object.keys(views);
  show(ids[(ids.indexOf(section) + step + ids.length) % ids.length]);
});

listen({
  open(data) {
    me = data.me;
    players = null;
    query = search.value = "";
    section = "players";
    app.hidden = false;
    draw();
    focusFirst();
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

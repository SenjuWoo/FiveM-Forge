import { h, icon, keys } from "./kit/dom.js";
import { listen, number, post, start, t } from "./kit/nui.js";
import { cityMap } from "./kit/map.js";
import { empty, search, win } from "./kit/parts.js";
import { sound } from "./kit/sound.js";

const app = document.getElementById("app");
await start();

let data = { places: [], categories: [], me: null, metric: true };
let map = null;
let query = "";
let hidden = new Set(); // categories that are switched off
let chosen = null;

const category = (place) => data.categories.find((c) => c.id === place.category) ?? data.categories[0];
const wanted = (place) => !hidden.has(place.category) && `${place.label} ${place.text ?? ""}`.toLowerCase().includes(query.trim().toLowerCase());

function distance(place) {
  if (!data.me) return "";
  const metres = Math.hypot(place.x - data.me.x, place.y - data.me.y);
  if (data.metric) return metres < 1000 ? `${Math.round(metres / 10) * 10} m` : `${number(Math.round(metres / 100) / 10)} km`;
  return `${number(Math.round(metres / 160.934) / 10)} mi`;
}

const list = h("div.k-scroll.k-list.places");
const said = h("p.k-said", { role: "status" });

function drawList() {
  const found = data.places.filter(wanted).sort((a, b) => (data.me ? Math.hypot(a.x - data.me.x, a.y - data.me.y) - Math.hypot(b.x - data.me.x, b.y - data.me.y) : 0));
  list.replaceChildren(...(found.length ? found.map((place) => h("button.k-row", { type: "button", "aria-current": place === chosen && "true", data: { place: place.id }, onclick: () => choose(place, true) },
    h("span.k-badge", { style: { background: category(place).colour } }, icon(category(place).icon)), h("span.is-grow", null, place.label, place.text && h("small", null, place.text)), h("span.k-num.k-muted", null, distance(place)))) : [empty(t("nothing"), t("nothing_hint"), "map-search")]));
  map.filter(wanted);
}

function choose(place, move) {
  chosen = place;
  if (move) map.look(place.x, place.y);
  map.choose(place.id);
  drawList();
  list.querySelector(`[data-place="${place.id}"]`)?.focus();
  go.disabled = false;
  go.removeAttribute("title");
}

async function waypoint(x, y, name) {
  const answer = await post("waypoint", { x, y });
  if (!answer?.ok) return;
  said.textContent = name ? t("waypoint_to", name) : t("waypoint_set");
  said.className = "k-said is-good";
  sound("success");
}
const go = h("button.k-btn.is-go.is-wide", { type: "button", data: { act: "go" }, onclick: () => waypoint(chosen.x, chosen.y, chosen.label) }, icon("route"), h("span"));

function draw() {
  map?.end();
  map = cityMap({
    pins: data.places.map((p) => ({ id: p.id, x: p.x, y: p.y, label: p.label, icon: category(p).icon, colour: category(p).colour })),
    pick: (pin) => choose(data.places.find((p) => p.id === pin.id), false),
    spot: (x, y) => waypoint(x, y),
    picture: data.picture,
    words: { in: t("zoom_in"), out: t("zoom_out"), me: t("where_i_am") },
  });
  go.lastChild.textContent = t("go_there");
  go.disabled = true;
  go.title = t("choose_first");
  const filter = (c) => h("button.k-chip.filter", { type: "button", "aria-pressed": String(!hidden.has(c.id)), onclick: (e) => {
    hidden.has(c.id) ? hidden.delete(c.id) : hidden.add(c.id);
    e.currentTarget.setAttribute("aria-pressed", String(!hidden.has(c.id)));
    drawList();
  } }, h("i", { style: { background: c.colour } }), c.label);
  app.replaceChildren(win({
    title: t("title"), icon: "map-2", width: "88rem", height: "56rem",
    body: h("div.k-split.city", null, h("div.k-pane.finder", null, search(t("search"), (value) => { query = value; drawList(); }), h("div.filters", null, data.categories.map(filter)), list, go), h("div.view", null, map.element, said)),
    foot: keys(["Enter", t("select")], [t("double_click"), t("waypoint")], ["Esc", t("close")]),
  }));
  drawList();
  map.me(data.me);
  if (data.me) map.look(data.me.x, data.me.y, 0.12);
}

listen({
  open(sent) {
    data = sent;
    query = "";
    hidden = new Set();
    chosen = null;
    said.textContent = "";
    app.hidden = false;
    draw();
    sound("open");
    app.querySelector("input[type=search]").focus();
  },
  me(place) {
    data.me = place;
    map?.me(place);
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
    map?.end();
    map = null;
  },
});

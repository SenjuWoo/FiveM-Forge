import { h, icon } from "./kit/dom.js";
import { listen, number, start, t } from "./kit/nui.js";
import { win } from "./kit/parts.js";

const app = document.getElementById("app");
await start();

let board = { title: "", columns: [], tiles: [], rows: 14, me: 0 };
let state = { players: [], slots: 0, tiles: {} };
let page = 0;
let timer = 0;

const online = h("span.k-chip.online");
const body = h("tbody");
const dots = h("p.k-muted.k-small.pages");
const TILE = {}; // tile id: its number

function cell(row, column) {
  const value = row[column.id];
  if (column.id === "ping") return h(`td.k-num.is-right${value > 150 ? ".is-bad" : value > 90 ? ".is-warn" : ""}`, null, `${value} ms`);
  if (typeof value === "number") return h(column.right ? "td.k-num.is-right" : "td.k-num", null, column.id === "id" ? value : number(value));
  return h(column.right ? "td.is-right" : "td", null, h("span.cut", null, value ?? "–"));
}

function fill() {
  const by = board.columns.find((c) => c.sort)?.id;
  const order = [...state.players].sort((a, b) => (by ? (b[by] ?? 0) - (a[by] ?? 0) : 0) || a.id - b.id);
  const pages = Math.max(1, Math.ceil(order.length / board.rows));
  page %= pages;
  body.replaceChildren(...order.slice(page * board.rows, (page + 1) * board.rows).map((row) => h(row.id === board.me ? "tr.is-on" : "tr", null, board.columns.map((c) => cell(row, c)))));
  online.textContent = `${number(state.players.length)} / ${number(state.slots)}`;
  dots.textContent = pages > 1 ? t("page_of", page + 1, pages) : "";
  for (const [id, element] of Object.entries(TILE)) element.textContent = number(state.tiles[id] ?? 0);
}

function draw() {
  app.replaceChildren(win({
    title: state.title ?? board.title, icon: "users-group", width: "56rem", side: online, close: false, role: "status",
    body: h("div.k-body.k-stack", null,
      board.tiles.length > 0 && h("div.k-tiles", null, board.tiles.map((tile) => h("div.k-tile.duty", null, icon(tile.icon), h("div", null, (TILE[tile.id] = h("b", null, "0")), h("span", null, tile.label))))),
      h("table.k-table", null, h("thead", null, h("tr", null, board.columns.map((c) => h(c.right ? "th.is-right" : "th", { scope: "col" }, c.label)))), body),
      dots),
  }));
  fill();
}

listen({
  open(sent) {
    board = sent;
    page = 0;
    app.hidden = false;
    draw();
    clearInterval(timer);
    timer = setInterval(() => { page += 1; fill(); }, 6000); // nobody can press "next" while holding the key
  },
  board(sent) {
    const title = state.title;
    state = sent;
    if (title === state.title) fill();
    else draw();
  },
  close() {
    clearInterval(timer);
    app.hidden = true;
    app.replaceChildren();
  },
});

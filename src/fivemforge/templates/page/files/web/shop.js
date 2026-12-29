import { h, icon, keys } from "./kit/dom.js";
import { focusFirst, listen, number, onStep, post, start, t } from "./kit/nui.js";
import { art, empty, search, tabs, win } from "./kit/parts.js";
import { sound } from "./kit/sound.js";

const app = document.getElementById("app");
await start();

let shop = { label: "", categories: [], goods: [], maxPerItem: 1, balance: { cash: 0, bank: 0 } };
let section = ""; // a category id, "" for everything
let query = "";
let paying = false;
/** @type {Map<string, number>} item: how many */
const basket = new Map();

const money = (amount) => `$${number(amount)}`;
const good = (item) => shop.goods.find((g) => g.item === item);

// ---- basket ----------------------------------------------------------------------------------------------------------

const said = h("p.k-said", { role: "status" });
function say(text, ok) {
  said.textContent = text;
  said.className = `k-said ${ok ? "is-good" : "is-bad"}`;
}

function put(item, count) {
  if (paying) return;
  if (count > 0) basket.set(item, Math.min(count, shop.maxPerItem));
  else basket.delete(item);
  say("", true);
  drawGoods();
  drawBasket();
}

async function pay(account) {
  paying = true;
  drawBasket();
  const answer = await post("buy", { account, lines: [...basket].map(([item, count]) => ({ item, count })) });
  if (answer?.ok) return; // the server's result comes as a message
  paying = false;
  say(t("refused"), false);
  drawBasket();
}

const side = h("aside.k-side.k-pane.basket");
function drawBasket() {
  const focused = document.activeElement?.closest?.(".basket [data-key]")?.dataset.key;
  const total = [...basket].reduce((sum, [item, count]) => sum + good(item).price * count, 0);
  const step = (item, label, by) => h("button.k-btn.is-icon", { type: "button", disabled: paying || (by > 0 && basket.get(item) >= shop.maxPerItem), data: { key: `${item}${by}` },
    title: by > 0 && basket.get(item) >= shop.maxPerItem && t("most"), "aria-label": t(by > 0 ? "more" : "less", label), onclick: () => put(item, basket.get(item) + by) }, icon(by > 0 ? "plus" : "minus"));
  const way = (account, name) => {
    const short = total > shop.balance[account];
    return h("div.way", null,
      h("button.k-btn.is-go.is-wide", { type: "button", disabled: paying || !total || short, "aria-describedby": `have-${account}`, data: { key: account }, onclick: () => pay(account) }, icon(name), t(`pay_${account}`)),
      h(total && short ? "small.is-bad" : "small.k-muted", { id: `have-${account}` }, total ? t("you_have", money(shop.balance[account])) : t("basket_first")));
  };

  side.replaceChildren(
    h("h2.k-h2", null, t("basket")),
    basket.size
      ? h("ul.k-scroll.lines", null, [...basket].map(([item, count]) => {
        const { label, price, ...look } = good(item);
        return h("li", null, art({ ...look, name: label }), h("div", null, h("strong", null, label), h("span.k-num", null, money(price * count))),
          h("div.k-stepper", null, step(item, label, -1), h("output", null, count), step(item, label, 1)));
      }))
      : empty(t("basket_empty"), t("basket_hint"), "basket"),
    h("div.total", null, h("p", null, h("span", null, t("total")), h("output.k-num", null, money(total))),
      h("div.ways", null, way("cash", "cash"), way("bank", "credit-card")), said));
  if (focused) (side.querySelector(`[data-key="${focused}"]:not(:disabled)`) ?? side.querySelector("button:not(:disabled)"))?.focus();
}

// ---- shelves -----------------------------------------------------------------------------------------------------------

const goods = h("div.k-wares.k-scroll");
function drawGoods() {
  const focused = document.activeElement?.dataset?.item;
  const wanted = query.trim().toLowerCase();
  const list = shop.goods.filter((g) => (!section || g.category === section) && g.label.toLowerCase().includes(wanted));
  goods.replaceChildren(...(list.length
    ? list.map((g) => h("button.k-card.k-ware", { type: "button", "aria-label": `${t("add", g.label)}, ${money(g.price)}`, data: { item: g.item }, onclick: () => put(g.item, (basket.get(g.item) ?? 0) + 1) },
      art({ ...g, name: g.label }), h("footer", null, h("strong", null, g.label), h("span.k-num", null, money(g.price))),
      basket.has(g.item) && h("span.k-count", null, basket.get(g.item))))
    : [empty(t("nothing"), t("nothing_hint"), "search")]));
  if (focused) goods.querySelector(`[data-item="${focused}"]`)?.focus();
}

const nav = h("div.sections");
const sections = () => [{ id: "", label: t("all") }, ...shop.categories];
function show(id, focus = true) {
  section = id;
  nav.replaceChildren(tabs(sections(), section, show));
  drawGoods();
  if (focus) nav.querySelector("[aria-current]").focus();
}

onStep((step) => {
  const ids = sections().map((s) => s.id);
  show(ids[(ids.indexOf(section) + step + ids.length) % ids.length]);
});

listen({
  open(data) {
    shop = data;
    query = "";
    paying = false;
    basket.clear();
    say("", true);
    show("", false);
    drawBasket();
    app.replaceChildren(win({
      title: shop.label, icon: "shopping-bag", width: "80rem", height: "50rem",
      body: h("div.k-split.shop", null, h("div.k-pane.shelves", null, h("div.k-line", null, nav, search(t("search"), (value) => { query = value; drawGoods(); })), goods), side),
      foot: keys(["Tab", t("move")], ["Enter", t("select")], ["PgDn", t("section")], ["Esc", t("close")]),
    }));
    app.hidden = false;
    sound("open");
    if (shop.goods.length) goods.querySelector("button").focus();
    else focusFirst();
  },
  result({ ok, text, total, balance }) {
    paying = false;
    if (balance) shop.balance = balance;
    if (ok) basket.clear();
    say(t(text, number(total ?? 0)), ok);
    sound(ok ? "coin" : "error");
    drawGoods();
    drawBasket();
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

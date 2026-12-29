import { h, icon, keys } from "./dom.js";
import { focusFirst, listen, number, onStep, post, start, t } from "./nui.js";

const app = document.getElementById("app");
await start();

let shop = { label: "", categories: [], goods: [], maxPerItem: 1, balance: { cash: 0, bank: 0 } };
let section = ""; // a category id, "" for everything
let query = "";
let paying = false;
/** @type {Map<string, number>} item: how many */
const basket = new Map();

const money = (amount) => `$${number(amount)}`;
const priceOf = (item) => shop.goods.find((g) => g.item === item).price;
const picture = (path) => path.replace(/^nui:\/\/([^/]+)/, "https://cfx-nui-$1");

// ---- basket ----------------------------------------------------------------------------------------------------------

const said = h("p.said", { role: "status" });
function say(text, good) {
  said.textContent = text;
  said.className = `said ${good ? "good-news" : "bad-news"}`;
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

const side = h("aside.basket");
function drawBasket() {
  const focused = document.activeElement?.closest?.(".basket [data-key]")?.dataset.key;
  const total = [...basket].reduce((sum, [item, count]) => sum + priceOf(item) * count, 0);
  const step = (item, label, by) => h("button.icon-btn", { type: "button", disabled: paying || (by > 0 && basket.get(item) >= shop.maxPerItem), data: { key: `${item}${by}` },
    "aria-label": t(by > 0 ? "more" : "less", label), onclick: () => put(item, basket.get(item) + by) }, icon(by > 0 ? "plus" : "minus"));
  const button = (account) => h("button.btn.go", { type: "button", disabled: paying || !total || total > shop.balance[account], data: { key: account }, onclick: () => pay(account) },
    t(`pay_${account}`), h("small", null, money(shop.balance[account])));

  side.replaceChildren(
    h("h2", null, t("basket")),
    basket.size
      ? h("ul.scroll", null, [...basket].map(([item, count]) => {
        const { label, price } = shop.goods.find((g) => g.item === item);
        return h("li", null, h("strong", null, label), h("div.stepper", null, step(item, label, -1), h("output", null, count), step(item, label, 1)), h("span", null, money(price * count)));
      }))
      : h("div.empty", null, h("strong", null, t("basket_empty")), t("basket_hint")),
    h("p.total", null, t("total"), h("output", null, money(total))),
    h("div.pay", null, button("cash"), button("bank")),
    said);
  if (focused) (side.querySelector(`[data-key="${focused}"]:not(:disabled)`) ?? side.querySelector("button:not(:disabled)"))?.focus();
}

// ---- shelves -----------------------------------------------------------------------------------------------------------

const goods = h("div.goods.scroll");
function drawGoods() {
  const focused = document.activeElement?.dataset?.item;
  const wanted = query.trim().toLowerCase();
  const list = shop.goods.filter((g) => (!section || g.category === section) && g.label.toLowerCase().includes(wanted));
  goods.replaceChildren(...(list.length
    ? list.map((g) => h("button.good", { type: "button", "aria-label": `${t("add", g.label)}, ${money(g.price)}`, data: { item: g.item }, onclick: () => put(g.item, (basket.get(g.item) ?? 0) + 1) },
      h("strong", null, g.label), h("span.price", null, money(g.price)),
      g.image && h("img", { src: picture(g.image), alt: "" }), basket.has(g.item) && h("span.count", null, basket.get(g.item))))
    : [h("div.empty", null, h("strong", null, t("nothing")), t("nothing_hint"))]));
  if (focused) goods.querySelector(`[data-item="${focused}"]`)?.focus();
}

const nav = h("nav");
function drawNav() {
  nav.replaceChildren(...[{ id: "", label: t("all") }, ...shop.categories].map(({ id, label }) =>
    h("button", { type: "button", "aria-current": id === section && "page", onclick: () => show(id) }, label, icon("arrow"))));
}

function show(id) {
  section = id;
  drawNav();
  drawGoods();
  nav.querySelector("[aria-current]").focus();
}

onStep((step) => {
  const ids = ["", ...shop.categories.map((c) => c.id)];
  show(ids[(ids.indexOf(section) + step + ids.length) % ids.length]);
});

listen({
  open(data) {
    shop = data;
    section = query = "";
    paying = false;
    basket.clear();
    say("", true);
    drawNav();
    drawGoods();
    drawBasket();
    app.replaceChildren(h("main.window", { role: "dialog", "aria-modal": "true", "aria-labelledby": "title" },
      h("header.sign", null, h("h1", { id: "title" }, shop.label),
        h("button.icon-btn.close", { type: "button", "aria-label": t("close"), onclick: () => post("close") }, icon("close"))),
      h("div.body", null, nav,
        h("div.shelves", null, h("input.input", { type: "search", placeholder: t("search"), "aria-label": t("search"), oninput: (e) => {
          query = e.target.value;
          drawGoods();
        } }), goods),
        side),
      h("footer", null, keys(["Tab", t("move")], ["Enter", t("select")], ["PgDn", t("section")], ["Esc", t("close")]))));
    app.hidden = false;
    if (shop.goods.length) goods.querySelector("button").focus();
    else focusFirst();
  },
  result({ ok, text, total, balance }) {
    paying = false;
    if (balance) shop.balance = balance;
    if (ok) basket.clear();
    say(t(text, number(total ?? 0)), ok);
    drawGoods();
    drawBasket();
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

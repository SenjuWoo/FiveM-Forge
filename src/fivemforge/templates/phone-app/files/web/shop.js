import { h, icon } from "./kit/dom.js";
import { focusFirst, listen, number, onBack, post, start, t } from "./kit/nui.js";
import { art, empty } from "./kit/parts.js";
import { bar, body, inside, tabs } from "./kit/phone.js";
import { sound } from "./kit/sound.js";

const app = document.getElementById("app");
await start();
const screen = body(app);
const ask = (what, data) => post("ask", { what, data }).then((answer) => answer ?? { problem: "no_answer" });

let shop = { goods: [], categories: [], fee: 0, most: 1 };
let state = { balance: 0, orders: [] };
let view = "goods"; // goods, basket, orders
let section = "";
let busy = false;
let since = performance.now(); // when the server told how long the orders need
const basket = new Map();

const money = (amount) => `$${number(amount)}`;
const good = (item) => shop.goods.find((one) => one.item === item) ?? { label: item };
const count = () => [...basket.values()].reduce((sum, one) => sum + one, 0);
const total = () => [...basket].reduce((sum, [item, many]) => sum + good(item).price * many, 0);
const said = h("p.k-said", { role: "status" });
function say(text, ok = false) {
  said.textContent = text;
  said.className = `k-said ${ok ? "is-good" : "is-bad"}`;
}
const dock = () => tabs([{ id: "goods", label: t("store"), icon: "building-store" }, { id: "basket", label: t("basket"), icon: "shopping-bag", count: count() }, { id: "orders", label: t("orders"), icon: "truck-delivery", count: state.orders.length }], view, go);

function go(to) {
  view = to;
  say("");
  draw();
  focusFirst();
}

function put(item, many) {
  if (many > 0) basket.set(item, Math.min(many, shop.most));
  else basket.delete(item);
  sound("click");
  draw();
}
const less = (item, name) => h("button.k-btn.is-icon", { type: "button", "aria-label": t("less", name), data: { key: `${item}-` }, onclick: () => put(item, basket.get(item) - 1) }, icon("minus"));
const more = (item, name) => h("button.k-btn.is-icon", { type: "button", "aria-label": t("more", name), data: { key: `${item}+` }, onclick: () => put(item, (basket.get(item) ?? 0) + 1) }, icon("plus"));

function goods() {
  return [bar(t("title"), { act: h("span.k-chip.k-num", { title: t("balance") }, icon("wallet"), money(state.balance)) }),
    h("div.k-view", null,
      h("div.kinds", null, [{ id: "", label: t("all"), icon: "category" }, ...shop.categories].map((one) => h("button.k-chip", { type: "button", "aria-pressed": String(one.id === section), data: { key: `kind${one.id}` }, onclick: () => { section = one.id; draw(); } }, icon(one.icon), one.label))),
      h("ul.goods", null, shop.goods.filter((one) => !section || one.category === section).map((one) => h("li.good", null, h("span.shelf", null, art({ ...one, name: one.label })), h("strong", null, one.label),
        h("div.k-line", null, h("span.k-num.price.is-grow", null, money(one.price)), basket.has(one.item) && less(one.item, one.label), basket.has(one.item) && h("b.k-num", null, basket.get(one.item)), more(one.item, one.label))))))];
}

function basketView() {
  const all = total() + shop.fee;
  const line = (label, amount, kind = "") => h(`div.sum${kind}`, null, h("span", null, label), h("span.k-num", null, money(amount)));
  return [bar(t("basket")), basket.size === 0 ? h("div.k-view", null, empty(t("basket_empty"), t("basket_hint"), "shopping-bag")) : h("div.k-view.k-stack", null,
    h("ul", null, [...basket].map(([item, many]) => h("li.line", null, h("span.small", null, art({ ...good(item), name: good(item).label })), h("span.is-grow", null, h("strong", null, good(item).label), h("small.k-num", null, money(good(item).price * many))), less(item, good(item).label), h("b.k-num", null, many), more(item, good(item).label)))),
    h("div.sums", null, line(t("goods"), total()), line(t("delivery"), shop.fee), line(t("together"), all, ".is-all")), said,
    h("button.k-btn.is-go.is-wide", { type: "button", data: { key: "buy", first: "" }, disabled: busy || all > state.balance, title: all > state.balance && t("no_money"), onclick: buy }, t("order_for", money(all))),
    all > state.balance && h("p.is-bad", null, t("no_money")))];
}

const left = (order) => Math.max(0, Math.ceil(order.left - (performance.now() - since) / 1000));
function ordersView() {
  return [bar(t("orders")), h("div.k-view.k-stack", null, said, state.orders.length === 0 ? empty(t("no_orders"), t("no_orders_hint"), "truck-delivery") : state.orders.map((order) => h("section.order", null,
    h("div.k-line", null, h("strong.is-grow", null, order.lines.map((line) => `${line.count} ${good(line.item).label}`).join(", ")), h("span.k-num", null, money(order.total))),
    left(order) > 0 ? h("p.k-line.way", null, icon("truck-delivery"), h("span", { data: { left: order.id } }, t("on_the_way", left(order))))
      : h("button.k-btn.is-go.is-wide", { type: "button", data: { key: `take${order.id}` }, disabled: busy, onclick: () => take(order) }, icon("package"), t("take")))))];
}

function draw() {
  const key = document.activeElement?.dataset?.key;
  const scroll = screen.querySelector(".k-view")?.scrollTop ?? 0;
  screen.replaceChildren(...{ goods, basket: basketView, orders: ordersView }[view](), dock());
  screen.querySelector(".k-view").scrollTop = scroll;
  if (key) [...screen.querySelectorAll("[data-key]")].find((one) => one.dataset.key === key)?.focus();
}

function take_in(answer) {
  since = performance.now();
  state = { balance: answer.balance ?? state.balance, orders: answer.orders ?? state.orders };
}

async function buy() {
  busy = true;
  draw();
  const answer = await ask("buy", { lines: [...basket].map(([item, many]) => ({ item, count: many })) });
  busy = false;
  if (answer.problem) { say(t(answer.problem)); return draw(); }
  basket.clear();
  sound("success");
  take_in(answer);
  go("orders");
  say(t("ordered"), true);
}

async function take(order) {
  busy = true;
  const answer = await ask("take", { id: order.id });
  busy = false;
  take_in(answer);
  say(answer.problem ? t(answer.problem) : t("taken"), !answer.problem);
  if (!answer.problem) sound("success");
  draw();
}

let clock = 0;
onBack(() => view !== "goods" && (go("goods"), true));
listen({
  async open(data) {
    shop = data;
    app.hidden = false;
    draw();
    clearInterval(clock);
    clock = setInterval(() => { // only the numbers change, so that nothing loses its focus
      if (view !== "orders" || document.hidden) return;
      for (const order of state.orders) {
        const text = screen.querySelector(`[data-left="${order.id}"]`);
        if (text && left(order) === 0) return draw();
        if (text) text.textContent = t("on_the_way", left(order));
      }
    }, 1000);
    const answer = await ask("start");
    if (answer.problem) return say(t(answer.problem));
    take_in(answer);
    draw();
    focusFirst();
  },
  close() {
    clearInterval(clock);
    app.hidden = true;
  },
  ready(answer) {
    take_in(answer);
    sound("notify");
    draw();
  },
});
if (inside) app.hidden = false;

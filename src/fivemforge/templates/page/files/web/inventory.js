import { h, icon, keys } from "./kit/dom.js";
import { grids } from "./kit/grid.js";
import { listen, number, post, start, t } from "./kit/nui.js";
import { art, bar, empty, stepper, win } from "./kit/parts.js";
import { sound } from "./kit/sound.js";

const app = document.getElementById("app");
await start();

let bags = []; // the own one, then the one beside it: { id, label, slots, weight, items }
let chosen = null; // { bag, slot }
let count = 1;
let timer = 0;

const slots = grids({
  move: (from, to, amount) => post("move", { from, to, count: amount }),
  quick: (from, amount) => transfer(from, amount),
  pick(place, it) {
    if (chosen?.bag === place.bag && chosen.slot === place.slot) return;
    chosen = place;
    count = it?.count ?? 1;
    drawCard();
  },
});

const kilo = (grams) => `${number(Math.round(grams / 100) / 10)} kg`;
const weight = (bag) => bag.items.reduce((sum, it) => sum + it.weight * it.count, 0);
const other = (id) => bags.find((b) => b.id !== id);

/** Where a thing goes when nobody says a slot: onto a stack that has room, else the first free slot. */
function freeSlot(bag, it) {
  const stack = bag.items.find((x) => x.name === it.name && x.count < x.stack);
  if (stack) return stack.slot;
  const taken = new Set(bag.items.map((x) => x.slot));
  return Array.from({ length: bag.slots }, (_, i) => i + 1).find((slot) => !taken.has(slot));
}

function transfer(from, amount) {
  const it = slots.thing(from);
  const to = other(from.bag);
  const slot = it && freeSlot(to, it);
  if (!slot) return say(t("no_room"), false);
  sound("tick");
  post("move", { from, to: { bag: to.id, slot }, count: amount });
}

// ---- one bag ------------------------------------------------------------------------------------------------------------

function bagView(bag) {
  const share = Math.min(100, (weight(bag) / bag.weight) * 100);
  const name = bag.id === "me" ? t("bag") : bag.label || t("ground");
  return h("section.k-pane.bag", { "aria-label": name },
    h("header", null, h("h2.k-h2", null, name), h(share > 90 ? "span.k-num.is-warn" : "span.k-num.k-muted", null, `${kilo(weight(bag))} / ${kilo(bag.weight)}`)),
    bar(share, share > 90 ? "var(--warn)" : null),
    h("div.k-scroll", null, slots.bag(bag.id, bag.slots, bag.items)));
}

// ---- what is chosen ---------------------------------------------------------------------------------------------------------

const said = h("p.k-said", { role: "status" });
function say(text, good) {
  said.textContent = text;
  said.className = `k-said ${good ? "is-good" : "is-bad"}`;
  sound(good ? "success" : "error");
  clearTimeout(timer);
  timer = setTimeout(() => (said.textContent = ""), 4000);
}

const card = h("section.k-pane.k-side.chosen");
function drawCard() {
  const it = chosen && slots.thing(chosen);
  if (!it) {
    card.replaceChildren(empty(t("nothing_chosen"), t("how"), "hand-grab"), said);
    return;
  }
  count = Math.min(Math.max(1, count), it.count);
  const mine = chosen.bag === "me";
  const act = (name, sign, go, props) => h("button.k-btn.is-wide", { type: "button", data: { act: name }, onclick: go, ...props }, icon(sign), t(name));
  card.replaceChildren(
    art({ ...it, name: it.name }),
    h("div", null, h("h2.k-h2", null, it.label), h("p.k-muted", null, it.text ?? "")),
    h("dl.k-facts", null, h("dt", null, t("amount")), h("dd.k-num", null, number(it.count)), h("dt", null, t("weight")), h("dd.k-num", null, kilo(it.weight * it.count))),
    it.count > 1 && h("div.how-many", null, stepper({ min: 1, max: it.count, value: count, label: t("amount"), changed: (value) => (count = value) }),
      h("button.k-btn.is-quiet", { type: "button", onclick: () => { count = Math.ceil(it.count / 2); drawCard(); } }, t("half")),
      h("button.k-btn.is-quiet", { type: "button", onclick: () => { count = it.count; drawCard(); } }, t("all"))),
    h("div.k-stack.acts", null,
      it.use && mine && h("button.k-btn.is-go.is-wide", { type: "button", data: { act: "use" }, onclick: () => post("use", { slot: chosen.slot }) }, icon("hand-click"), t("use")),
      act(mine ? (other("me").id.startsWith("stash") ? "store" : "drop") : "take", mine ? "arrow-right" : "arrow-left", () => transfer(chosen, count)),
      mine && act("give", "hand-finger", async () => {
        const answer = await post("give", { slot: chosen.slot, count });
        if (!answer?.ok) say(t("nobody_near"), false);
      })),
    said);
}

// ---- the window ----------------------------------------------------------------------------------------------------------------

function draw() {
  const at = document.activeElement?.classList.contains("k-slot") ? { ...document.activeElement.dataset } : null;
  const act = document.activeElement?.dataset?.act;
  app.replaceChildren(win({
    title: t("title"), icon: "backpack", width: "83rem", height: "50rem",
    body: h("div.k-split.bags", null, bagView(bags[0]), card, bagView(bags[1])),
    foot: keys([t("mouse"), t("drag")], [t("right_mouse"), t("half")], ["Shift", t("over")], ["Enter", t("pick_up")], ["Esc", t("close")]),
  }));
  drawCard();
  if (at) app.querySelector(`[data-bag="${at.bag}"][data-slot="${at.slot}"]`)?.focus();
  else if (act) (card.querySelector(`[data-act="${act}"]`) ?? app.querySelector(".k-slot"))?.focus();
}

function set(list) {
  for (const bag of bags) if (!list.some((b) => b.id === bag.id)) slots.forget(bag.id);
  if (chosen && !list.some((b) => b.id === chosen.bag)) chosen = { bag: list[1].id, slot: chosen.slot }; // the ground got a name
  bags = list;
}

listen({
  open(data) {
    slots.hotkeys = data.hotkeys;
    chosen = null;
    set(data.bags);
    app.hidden = false;
    draw();
    sound("open");
    app.querySelector(".k-slot").focus();
  },
  bags(list) {
    set(list);
    draw();
  },
  said({ text, good }) {
    say(t(text), good);
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
    slots.clear();
    bags = [];
  },
});

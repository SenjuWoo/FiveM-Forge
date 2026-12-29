import { h, icon } from "./kit/dom.js";
import { focusFirst, listen, onBack, post, settings, start, t } from "./kit/nui.js";
import { ask as sure, empty } from "./kit/parts.js";
import { bar, body, inside, tabs } from "./kit/phone.js";
import { sound } from "./kit/sound.js";
import { PARTS, portrait } from "./portrait.js";

const app = document.getElementById("app");
await start();
const screen = body(app);
const ask = (what, data) => post("ask", { what, data }).then((answer) => answer ?? { problem: "no_answer" });

let interests = [];
let me = null;
let hidden = false;
let deck = [];
let matches = [];
let view = "deck"; // deck, matches, me, or the number of a match
let messages = [];
let busy = false;

const said = h("p.k-said.is-bad", { role: "alert" });
const say = (answer) => { said.textContent = answer?.problem ? t(answer.problem) : ""; return answer; };
const chips = (ids) => h("ul.chips", null, ids.map((id) => interests.find((one) => one.id === id)).filter(Boolean).map((one) => h("li", null, icon(one.icon), one.label)));
const dock = () => tabs([{ id: "deck", label: t("discover"), icon: "cards" }, { id: "matches", label: t("matches"), icon: "heart", count: matches.filter((one) => one.fresh).length }, { id: "me", label: t("profile"), icon: "user-circle" }], view, go);
const show = (...parts) => { screen.replaceChildren(...parts); focusFirst(); };

function go(to) {
  view = to;
  say();
  if (!me && to !== "me") view = "me";
  if (view === "deck") drawDeck();
  else if (view === "matches") drawMatches();
  else if (view === "me") drawMe();
  else openTalk(view);
}

function take_in(answer) {
  if (!answer.me) return;
  me = answer.me;
  hidden = answer.hidden === true;
  deck = answer.deck;
  matches = answer.matches;
}

// ---- discover ---------------------------------------------------------------------------------------------------------

const card = (one) => h("article.card", { data: { number: one.number } }, portrait(one.look, one.name),
  h("div.about", null, h("h2", null, `${one.name}, ${one.age}`), one.about && h("p", null, one.about), chips(one.interests)), h("b.stamp.is-yes", { "aria-hidden": "true" }, t("like")), h("b.stamp.is-no", { "aria-hidden": "true" }, t("pass")));

function drawDeck() {
  if (!deck.length) {
    return show(bar(t("title")), h("div.k-view", null, empty(t("nobody_left"), t("nobody_left_hint"), "heart"), h("button.k-btn.is-wide", { type: "button", onclick: async () => { take_in(say(await ask("again"))); drawDeck(); } }, icon("refresh"), t("again"))), dock());
  }
  const top = card(deck[0]);
  show(bar(t("title")), h("div.deck", null, deck[1] && card(deck[1]), top, said), h("div.choose", null,
    h("button.round.is-no", { type: "button", "aria-label": t("pass"), data: { act: "pass" }, onclick: () => choose(false) }, icon("x")),
    h("button.round.is-yes", { type: "button", "aria-label": t("like"), data: { act: "like", first: "" }, onclick: () => choose(true) }, icon("heart"))), dock());
  drag(top);
}

/** The card follows the finger; far enough to one side is an answer. */
function drag(top) {
  let from = null;
  const lean = (x) => {
    top.style.transform = x ? `translateX(${x}px) rotate(${x / 18}deg)` : "";
    top.style.setProperty("--yes", String(Math.max(0, Math.min(1, x / 90))));
    top.style.setProperty("--no", String(Math.max(0, Math.min(1, -x / 90))));
  };
  top.onpointerdown = (e) => { from = e.clientX; top.setPointerCapture(e.pointerId); top.classList.add("is-held"); };
  top.onpointermove = (e) => { if (from !== null) lean(e.clientX - from); };
  top.onpointerup = top.onpointercancel = (e) => {
    if (from === null) return;
    const x = e.type === "pointerup" ? e.clientX - from : 0;
    from = null;
    top.classList.remove("is-held");
    if (Math.abs(x) > top.clientWidth * 0.28) choose(x > 0);
    else lean(0);
  };
}

async function choose(like) {
  if (busy || !deck.length) return;
  busy = true;
  const [one] = deck;
  const top = screen.querySelector(`.card[data-number="${one.number}"]`);
  top.classList.add(like ? "goes-right" : "goes-left");
  sound(like ? "click" : "tick");
  const [answer] = await Promise.all([ask("choose", { number: one.number, like }), new Promise((done) => setTimeout(done, settings.calm ? 0 : 240))]);
  busy = false;
  if (answer.problem) say(answer);
  deck = deck.filter((other) => other !== one);
  drawDeck();
  if (answer.match) both(one);
}

/** Two people like each other. */
function both(one) {
  sound("success");
  matches = [{ who: one, last: null, fresh: true, at: Date.now() / 1000 }, ...matches.filter((other) => other.who.number !== one.number)];
  const close = () => { box.remove(); drawDeck(); };
  const box = h("div.both", { role: "dialog", "aria-modal": "true", "aria-label": t("its_a_match") }, h("h2", null, t("its_a_match")), h("div.pair", null, portrait(me.look, me.name), portrait(one.look, one.name)), h("p", null, t("both_like", one.name)),
    h("button.k-btn.is-go.is-wide", { type: "button", data: { act: "write" }, onclick: () => { box.remove(); go(one.number); } }, t("say_hello")), h("button.k-btn.is-wide", { type: "button", data: { act: "later" }, onclick: close }, t("later")));
  [...screen.children].forEach((el) => { el.inert = true; }); // drawn anew by whatever closes the box
  screen.append(box);
  box.querySelector("button").focus();
}

// ---- matches ----------------------------------------------------------------------------------------------------------

function drawMatches() {
  show(bar(t("matches")), h("div.k-view", null, matches.length === 0 ? empty(t("no_matches"), t("no_matches_hint"), "heart") : matches.map((one) => h("button.k-cell", { type: "button", data: { talk: one.who.number }, onclick: () => go(one.who.number) },
    h("span.k-face", null, portrait(one.who.look, "")), h("span.is-grow", null, h("strong", null, one.who.name), h("small", null, one.last ? (one.last.mine ? t("you_said", one.last.text) : one.last.text) : t("say_hello"))), one.fresh && h("i.fresh", { role: "img", "aria-label": t("new") })))), dock());
}

const list = h("ol.talk");
const drawTalk = () => {
  list.replaceChildren(...messages.map((one) => h(`li${one.mine ? ".is-mine" : ""}`, null, h("p", null, one.text))));
  if (list.parentElement) list.parentElement.scrollTop = list.parentElement.scrollHeight;
};

async function openTalk(number) {
  const match = matches.find((one) => one.who.number === number);
  if (!match) return go("matches");
  match.fresh = false;
  messages = [];
  list.replaceChildren();
  const field = h("input.k-input", { type: "text", maxlength: 240, placeholder: t("write"), "aria-label": t("write"), data: { first: "" } });
  const part = async () => {
    if (!(await sure({ title: t("part_title", match.who.name), text: t("part_text"), yes: t("part"), danger: true }))) return;
    take_in(say(await ask("part", { number })));
    go("matches");
  };
  screen.replaceChildren(bar(match.who.name, { back: () => go("matches"), act: h("button.k-x", { type: "button", "aria-label": t("part"), data: { act: "part" }, onclick: part }, icon("heart-broken")) }),
    h("div.k-view", null, h("div.who", null, h("span.k-face", null, portrait(match.who.look, match.who.name)), h("p.k-muted", null, match.who.about), chips(match.who.interests)), list),
    h("form.writer", { onsubmit: async (e) => {
      e.preventDefault();
      const text = field.value.trim();
      if (!text || say(await ask("write", { number, text })).problem) return;
      field.value = "";
      messages.push({ text, mine: true });
      match.last = { text, mine: true };
      drawTalk();
    } }, said, h("div.k-line", null, field, h("button.k-btn.is-go.is-icon", { "aria-label": t("send") }, icon("send")))));
  field.focus();
  const answer = say(await ask("read", { number }));
  if (view !== number || answer.problem) return;
  messages = answer.messages;
  drawTalk();
}

// ---- the own profile --------------------------------------------------------------------------------------------------

let draft = { name: "", age: 25, about: "", interests: [], look: { skin: 1, hair: 1, colour: 1, coat: 1, backdrop: 0, extra: 0 } };

function drawMe() {
  const now = me ? { ...me, look: { ...me.look }, interests: [...me.interests] } : draft;
  const picture = h("div.mirror", null, portrait(now.look, t("your_picture")));
  const turn = (part, by) => () => {
    now.look[part] = (now.look[part] + by + PARTS[part]) % PARTS[part];
    picture.replaceChildren(portrait(now.look, t("your_picture")));
  };
  const name = h("input.k-input", { type: "text", maxlength: 24, value: now.name, required: true });
  const age = h("input.k-input", { type: "number", min: 18, max: 90, value: now.age, required: true });
  const about = h("textarea.k-input", { rows: 3, maxlength: 160, value: now.about });
  const seen = h("input", { type: "checkbox", role: "switch", checked: !hidden });
  const pick = interests.map((one) => h("button.k-chip", { type: "button", "aria-pressed": String(now.interests.includes(one.id)), data: { interest: one.id }, onclick(e) {
    const on = now.interests.includes(one.id);
    if (!on && now.interests.length === 4) return;
    now.interests = on ? now.interests.filter((id) => id !== one.id) : [...now.interests, one.id];
    e.currentTarget.setAttribute("aria-pressed", String(!on));
  } }, icon(one.icon), one.label));
  screen.replaceChildren(bar(me ? t("profile") : t("hello")), h("form.k-view.k-stack", { novalidate: "", onsubmit: async (e) => {
    e.preventDefault();
    const answer = say(await ask("profile", { name: name.value, age: Number(age.value), about: about.value.trim(), interests: now.interests, look: now.look, hidden: !seen.checked }));
    if (answer.problem) return said.scrollIntoView({ block: "nearest" });
    take_in(answer);
    go("deck");
  } },
    h("div.maker", null, picture, h("div.turns", null, Object.keys(PARTS).map((part) => h("div.turn", null, h("button.k-btn.is-icon", { type: "button", "aria-label": t("before", t(part)), onclick: turn(part, -1) }, icon("chevron-left")), h("span", null, t(part)), h("button.k-btn.is-icon", { type: "button", "aria-label": t("after", t(part)), data: { turn: part }, onclick: turn(part, 1) }, icon("chevron-right")))))),
    h("div.two", null, h("label.k-field", null, h("span", null, t("name")), name), h("label.k-field", null, h("span", null, t("age")), age)),
    h("label.k-field", null, h("span", null, t("about")), about),
    h("fieldset.k-field", null, h("legend", null, t("likes")), h("div.pick", null, pick)),
    me && h("label.k-switch", null, h("span", null, t("visible")), seen),
    said, h("button.k-btn.is-go.is-wide", { data: { act: "save" } }, me ? t("save") : t("begin"))), ...(me ? [dock()] : []));
  if (me) focusFirst();
  else name.focus({ preventScroll: true });
}

onBack(() => {
  const box = screen.querySelector(".both");
  if (box) { box.remove(); drawDeck(); return true; }
  if (view === "deck" || !me) return false;
  go(typeof view === "number" ? "matches" : "deck");
  return true;
});

listen({
  async open(data) {
    interests = data.interests;
    app.hidden = false;
    const answer = say(await ask("start"));
    draft.name = answer.name ?? "";
    take_in(answer);
    go("deck");
  },
  close() { app.hidden = true; },
  match({ who }) {
    matches = [{ who, last: null, fresh: true }, ...matches];
    sound("notify");
    if (view === "matches") drawMatches();
  },
  message({ number, message }) {
    const match = matches.find((one) => one.who.number === number);
    if (!match) return;
    match.last = message;
    if (view === number) { messages.push(message); return drawTalk(); }
    match.fresh = true;
    sound("notify");
    if (view === "matches") drawMatches();
  },
  parted({ number }) {
    matches = matches.filter((one) => one.who.number !== number);
    if (view === number || view === "matches") go("matches");
  },
});
if (inside) app.hidden = false;

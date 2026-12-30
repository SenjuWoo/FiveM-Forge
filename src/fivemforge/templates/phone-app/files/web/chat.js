import { h, icon } from "./kit/dom.js";
import { change, focusFirst, listen, onBack, post, settings, start, t } from "./kit/nui.js";
import { empty, face } from "./kit/parts.js";
import { bar, body, inside, tabs } from "./kit/phone.js";

const app = document.getElementById("app");
await start();
const screen = body(app);
const ask = (what, data) => post("ask", { what, data }).then((answer) => answer ?? { problem: "no_answer" });

let rooms = [];
let state = { name: "", rooms: {}, moderator: false };
let view = "rooms"; // rooms, name, or the id of a room
let messages = [];
const mine = new Set(); // what this player wrote, as "room/id": the answer and the message itself come in either order
const own = (room, message) => { if (mine.has(`${room}/${message.id}`)) message.mine = true; return message; };
const read = { ...settings.read }; // the newest message this player has seen in each room

const time = (at) => new Date(at * 1000).toLocaleTimeString(settings.language, { hour: "2-digit", minute: "2-digit" });
const said = h("p.k-said.is-bad", { role: "alert" });
const say = (answer) => { said.textContent = answer?.problem ? t(answer.problem) : ""; return answer; };
const unread = (id) => Math.max(0, (state.rooms[id]?.newest ?? 0) - (read[id] ?? 0));
const dock = () => tabs([{ id: "rooms", label: t("rooms"), icon: "messages", count: rooms.reduce((sum, room) => sum + (unread(room.id) > 0), 0) }, { id: "name", label: t("you"), icon: "user-circle" }], view, go);

function go(to) {
  view = to;
  say();
  if (to === "rooms") drawRooms();
  else if (to === "name") drawName();
  else openRoom(to);
}

function drawRooms() {
  screen.replaceChildren(bar(t("title")), h("div.k-view", null, rooms.map((room) => {
    const last = state.rooms[room.id]?.last;
    return h("button.k-cell", { type: "button", data: { room: room.id }, onclick: () => go(room.id) },
      h("span.k-face", { style: { background: room.colour } }, icon(room.icon)),
      h("span.is-grow", null, h("strong", null, room.label), h("small", null, last ? `${last.name}: ${last.text}` : room.about)),
      h("span.aside", null, last && h("small", null, time(last.at)), unread(room.id) > 0 && h("b.k-dot", null, Math.min(99, unread(room.id)))));
  })), dock());
  focusFirst();
}

function drawName() {
  const field = h("input.k-input", { type: "text", maxlength: 20, value: state.name, "aria-label": t("your_name"), data: { first: "" } });
  screen.replaceChildren(bar(t("you")), h("form.k-view.k-stack.me", { onsubmit: async (e) => {
    e.preventDefault();
    const answer = say(await ask("rename", { name: field.value }));
    if (answer.problem) return;
    state.name = answer.name;
    go("rooms");
  } }, face(state.name), h("label.k-field", null, h("span", null, t("your_name")), field), h("p.k-muted", null, t("name_hint")), said, h("button.k-btn.is-go.is-wide", null, t("save"))), dock());
  focusFirst();
}

const list = h("ol.talk");
const field = h("textarea.k-input", { rows: 1, maxlength: 240, "aria-label": t("write"), placeholder: t("write"), data: { first: "" }, onkeydown(e) {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); }
}, oninput() { field.style.height = "auto"; field.style.height = `${field.scrollHeight + 2}px`; } });

function bubble(message, before) {
  const first = before?.name !== message.name || Boolean(before?.mine) !== Boolean(message.mine) || message.at - before.at > 300;
  return h(`li${message.mine ? ".is-mine" : ""}${first ? ".is-first" : ""}`, null,
    first && !message.mine && face(message.name),
    h("div.bubble", null, first && !message.mine && h("b", null, message.name), h("p", null, message.text), h("small", null, time(message.at))),
    (message.mine || state.moderator) && h("button.k-x", { type: "button", "aria-label": t("delete"), onclick: async () => say(await ask("delete", { room: view, id: message.id })) }, icon("trash")));
}

function drawTalk() {
  const box = list.parentElement;
  list.replaceChildren(...messages.map((message, i) => bubble(message, messages[i - 1])));
  if (!messages.length) list.append(h("li.none", null, empty(t("nothing_yet"), t("first_word"), "messages")));
  if (box) box.scrollTop = box.scrollHeight;
  const newest = messages.at(-1)?.id ?? 0;
  if (newest <= (read[view] ?? 0)) return;
  read[view] = newest;
  change({ read });
}

async function openRoom(id) {
  const room = rooms.find((one) => one.id === id);
  messages = [];
  list.replaceChildren();
  screen.replaceChildren(bar(room.label, { back: () => go("rooms") }), h("div.k-view", null, list), h("form.writer", { onsubmit: (e) => { e.preventDefault(); send(); } }, said, h("div.k-line", null, field, h("button.k-btn.is-go.is-icon", { "aria-label": t("send") }, icon("send")))));
  field.focus();
  const answer = say(await ask("read", { room: id }));
  if (view !== id || answer.problem) return;
  const there = new Set(answer.messages.map((one) => one.id));
  messages = [...answer.messages, ...messages.filter((one) => !there.has(one.id))]; // one may have come while the room was read
  drawTalk();
}

async function send() {
  const text = field.value.trim(), room = view;
  if (!text) return;
  const answer = say(await ask("write", { room, text }));
  if (answer.problem) return;
  mine.add(`${room}/${answer.id}`); // the message itself goes to everybody, without a word whose it is
  if (view !== room) return;
  field.value = "";
  field.style.height = "auto";
  messages.forEach((one) => own(room, one));
  drawTalk();
}

onBack(() => view !== "rooms" && (go("rooms"), true));
listen({
  async open(data) {
    rooms = data.rooms;
    app.hidden = false;
    state = { ...state, ...say(await ask("start")) };
    go("rooms");
  },
  close() { app.hidden = true; },
  message({ room, message }) {
    state.rooms[room] = { last: own(room, message), newest: message.id };
    if (view === room) {
      if (!messages.some((one) => one.id === message.id)) messages.push(message);
      drawTalk();
    } else if (view === "rooms") drawRooms();
  },
  gone({ room, id }) {
    if (view !== room) return;
    messages = messages.filter((one) => one.id !== id);
    drawTalk();
  },
});
if (inside) app.hidden = false;

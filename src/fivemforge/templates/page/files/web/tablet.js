import { h, icon } from "./kit/dom.js";
import { focusFirst, listen, number, onBack, post, start, t } from "./kit/nui.js";
import { empty, settingsForm } from "./kit/parts.js";
import { sound } from "./kit/sound.js";

const app = document.getElementById("app");
const { languages } = await start();

let data = { clock: "", metric: true, places: [], notes: [], maxNotes: 0 };
let open = null; // the app on screen, null for the home screen
let note = null; // the note in the editor

// A new app is one entry here and one function that returns its elements.
const APPS = [
  { id: "places", icon: "map-pin", colour: "#1f7a4d", view: places },
  { id: "notes", icon: "note", colour: "#b5791a", view: notes },
  { id: "settings", icon: "settings", colour: "#4b5563", view: () => [settingsForm(languages, draw)] },
];

// ---- places ------------------------------------------------------------------------------------------------------------

function distance(metres) {
  if (data.metric) return metres < 1000 ? `${Math.round(metres / 10) * 10} m` : `${number(Math.round(metres / 100) / 10)} km`;
  const miles = metres / 1609.34;
  return miles < 0.2 ? `${Math.round((metres * 3.28084) / 50) * 50} ft` : `${number(Math.round(miles * 10) / 10)} mi`;
}

function places() {
  const said = h("p.k-said.k-muted", { role: "status" }, t("places_hint"));
  const go = async (place) => {
    const answer = await post("waypoint", { id: place.id });
    if (!answer?.ok) return;
    said.textContent = t("waypoint_set", place.label);
    said.className = "k-said is-good";
    sound("success");
  };
  return [
    h("div.k-scroll.k-list.is-group", null, data.places.map((place) =>
      h("button.k-row", { type: "button", onclick: () => go(place) }, icon("map-pin"), h("span.is-grow", null, place.label, h("small", null, place.area)), h("span.k-num", null, distance(place.metres))))),
    said,
  ];
}

// ---- notes -------------------------------------------------------------------------------------------------------------

let timer = 0;
function save() {
  clearTimeout(timer);
  timer = setTimeout(() => post("notes", data.notes), 400);
}

function notes() {
  const label = (n) => n.title.trim() || t("untitled");
  const list = h("div.k-list.k-scroll");
  const drawList = () => list.replaceChildren(...data.notes.map((n) =>
    h("button.k-row", { type: "button", "aria-current": n === note && "true", onclick: () => pick(n) }, h("span", null, label(n), h("small", null, n.text.split("\n")[0].slice(0, 40))))));
  const pick = (n) => {
    note = n;
    draw();
  };

  const full = data.notes.length >= data.maxNotes;
  const add = h("button.k-btn.is-go", { type: "button", data: { first: "" }, disabled: full, title: full && t("notes_full", data.maxNotes), onclick: () => {
    data.notes.unshift({ title: "", text: "" });
    pick(data.notes[0]);
    save();
    app.querySelector(".editor input").focus();
  } }, icon("plus"), t("new_note"));

  drawList();
  const editor = note
    ? h("div.editor", null,
      h("input.k-input", { value: note.title, maxlength: 60, placeholder: t("note_title"), "aria-label": t("note_title"), oninput: (e) => { note.title = e.target.value; drawList(); save(); } }),
      h("textarea.k-input.k-scroll", { value: note.text, maxlength: 4000, placeholder: t("note_text"), "aria-label": t("note_text"), oninput: (e) => { note.text = e.target.value; save(); } }),
      h("button.k-btn.is-stop", { type: "button", onclick: () => {
        data.notes.splice(data.notes.indexOf(note), 1);
        pick(data.notes[0] ?? null);
        save();
        focusFirst();
      } }, icon("trash"), t("delete")))
    : empty(t("no_notes"), t("no_notes_hint"), "note");
  return [h("div.notebook", null, list, editor), full && h("p.k-said.is-warn", { role: "status" }, t("notes_full", data.maxNotes)), { action: add }];
}

// ---- the device ------------------------------------------------------------------------------------------------------------

const clocks = [h("time.k-num"), h("time.k-num")]; // the big one at home, the small one in the status bar

function home() {
  return h("div.home", null, h("div.now", null, clocks[0]),
    h("div.apps", null, APPS.map((a) => h("button.app", { type: "button", data: { app: a.id }, onclick: () => go(a) }, h("span.tile", { style: { "--tile": a.colour } }, icon(a.icon)), h("span", null, t(a.id))))));
}

function appView({ id, view }) {
  const parts = view().filter(Boolean);
  const action = parts.find((p) => p.action)?.action;
  return h("section.app-view", null,
    h("header.k-line", null, h("button.k-btn.is-icon.back", { type: "button", "aria-label": t("home"), onclick: () => go(null) }, icon("arrow-left")), h("h1.k-h2.is-grow", null, t(id)), action),
    ...parts.filter((p) => !p.action));
}

function draw() {
  clocks.forEach((clock) => (clock.textContent = data.clock));
  app.replaceChildren(h("main.device", { role: "dialog", "aria-modal": "true", "aria-label": open ? t(open.id) : t("home") },
    h(open ? "div.screen" : "div.screen.is-home", null,
      h("div.status", null, clocks[1], h("span.k-line", null, icon("wifi"), icon("battery-3"),
        h("button.k-x", { type: "button", "aria-label": t("close"), onclick: () => post("close") }, icon("x")))),
      open ? appView(open) : home())));
}

function go(next) {
  const from = open;
  open = next;
  note = next?.id === "notes" ? data.notes[0] ?? null : null;
  draw();
  if (from) app.querySelector(`[data-app="${from.id}"]`)?.focus();
  else focusFirst();
}

onBack(() => {
  if (!open) return false;
  go(null);
  return true;
});

listen({
  open(sent) {
    data = sent;
    app.hidden = false;
    open = null;
    draw();
    sound("open");
    app.querySelector(".apps button").focus();
  },
  clock(now) {
    data.clock = now;
    clocks.forEach((clock) => (clock.textContent = now));
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

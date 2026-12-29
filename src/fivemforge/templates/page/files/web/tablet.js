import { h, icon } from "./dom.js";
import { change, focusFirst, listen, number, onBack, post, settings, start, t } from "./nui.js";

const app = document.getElementById("app");
const { languages } = await start();

let data = { clock: "", metric: true, places: [], notes: [], maxNotes: 0 };
let open = null; // the app on screen, null for the home screen
let note = null; // the note in the editor

const clock = h("time");
const small = h("time");

// ---- places ------------------------------------------------------------------------------------------------------------

function distance(metres) {
  if (data.metric) return metres < 1000 ? `${Math.round(metres / 10) * 10} m` : `${number(Math.round(metres / 100) / 10)} km`;
  const miles = metres / 1609.34;
  return miles < 0.2 ? `${Math.round((metres * 3.28084) / 50) * 50} ft` : `${number(Math.round(miles * 10) / 10)} mi`;
}

function places() {
  const said = h("p.said", { role: "status" }, t("places_hint"));
  const go = async (place) => {
    const answer = await post("waypoint", { id: place.id });
    if (answer?.ok) said.textContent = t("waypoint_set", place.label);
  };
  return [
    h("div.sign.guide", null, h("ul.scroll", null, data.places.map((place) => h("li", null,
      h("button", { type: "button", onclick: () => go(place) }, h("span", null, place.label), h("small", null, place.area), h("span", null, distance(place.metres))))))),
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
  const list = h("ul.scroll");
  const drawList = () => list.replaceChildren(...data.notes.map((n) => h("li", null,
    h("button", { type: "button", "aria-current": n === note && "true", onclick: () => pick(n) }, label(n)))));
  const pick = (n) => {
    note = n;
    draw();
  };

  const add = h("button.btn.go", { type: "button", data: { first: "" }, disabled: data.notes.length >= data.maxNotes, onclick: () => {
    data.notes.unshift({ title: "", text: "" });
    pick(data.notes[0]);
    save();
    app.querySelector(".editor input").focus();
  } }, icon("plus"), t("new_note"));

  drawList();
  const editor = note
    ? h("div.editor", null,
      h("input.input", { value: note.title, maxlength: 60, placeholder: t("note_title"), "aria-label": t("note_title"), oninput: (e) => { note.title = e.target.value; drawList(); save(); } }),
      h("textarea.input.scroll", { value: note.text, maxlength: 4000, placeholder: t("note_text"), "aria-label": t("note_text"), oninput: (e) => { note.text = e.target.value; save(); } }),
      h("button.btn.stop", { type: "button", onclick: () => {
        data.notes.splice(data.notes.indexOf(note), 1);
        pick(data.notes[0] ?? null);
        save();
        focusFirst();
      } }, t("delete")))
    : h("div.empty", null, h("strong", null, t("no_notes")), t("no_notes_hint"));
  return [
    h("div.notebook", null, list, editor),
    data.notes.length >= data.maxNotes && h("p.said", { role: "status" }, t("notes_full", data.maxNotes)),
    { action: add },
  ];
}

// ---- settings ------------------------------------------------------------------------------------------------------------

function settingsView() {
  const shown = h("output", null, `${Math.round(settings.scale * 100)} %`);
  return [h("div.settings", null,
    h("label.field", null, h("span", null, t("scale"), shown),
      h("input.range", { type: "range", min: 0.8, max: 1.3, step: 0.05, value: settings.scale, "aria-label": t("scale"), data: { first: "" },
        oninput: (e) => (shown.textContent = `${Math.round(e.target.value * 100)} %`),
        onchange: (e) => change({ scale: Number(e.target.value) }) })),
    h("label.switch", null, h("span", null, t("calm"), h("br"), h("span.hint", null, t("calm_hint"))),
      h("input", { type: "checkbox", role: "switch", checked: settings.calm, onchange: (e) => change({ calm: e.target.checked }) })),
    h("label.field", null, t("language"),
      h("select.input", { onchange: (e) => change({ language: e.target.value }).then(draw) },
        languages.map((l) => h("option", { value: l.id, selected: l.id === settings.language }, l.label)))))];
}

// ---- the device ------------------------------------------------------------------------------------------------------------

// A new app is one entry here and one function that returns its elements.
const APPS = [
  { id: "places", look: "places", icon: "pin", view: places },
  { id: "notes", look: "notes", icon: "note", view: notes },
  { id: "settings", look: "settings-app", icon: "gear", view: settingsView },
];

function home() {
  return h("div.home", null, clock,
    h("div.apps", null, APPS.map((a) => h(`button.${a.look}`, { type: "button", onclick: () => go(a) }, h("span.app-sign", null, icon(a.icon)), t(a.id)))));
}

function appView({ id, view }) {
  const parts = view().filter(Boolean);
  const action = parts.find((p) => p.action)?.action;
  return h("section.app", null,
    h("header", null, h("button.icon-btn.back", { type: "button", "aria-label": t("home"), onclick: () => go(null) }, icon("arrow")), h("h1", null, t(id)), action),
    ...parts.filter((p) => !p.action));
}

function draw() {
  clock.textContent = small.textContent = data.clock;
  app.replaceChildren(h("main.window.device", { role: "dialog", "aria-modal": "true", "aria-label": open ? t(open.id) : t("home") },
    h("div.screen", null,
      h("div.status", null, open ? small : h("span"), h("button.icon-btn", { type: "button", "aria-label": t("close"), onclick: () => post("close") }, icon("close"))),
      open ? appView(open) : home())));
}

function go(next) {
  const from = open;
  open = next;
  note = next?.id === "notes" ? data.notes[0] ?? null : null;
  draw();
  if (from) app.querySelector(`.${from.look}`)?.focus();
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
    app.querySelector(".apps button").focus();
  },
  clock(now) {
    clock.textContent = small.textContent = data.clock = now;
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

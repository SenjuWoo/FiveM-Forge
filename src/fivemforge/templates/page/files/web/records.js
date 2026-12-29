import { h, icon, keys } from "./kit/dom.js";
import { focusFirst, listen, number, onBack, onStep, post, settings, start, t } from "./kit/nui.js";
import { ask, empty, picture, search, settingsForm, table, tabs, win } from "./kit/parts.js";
import { sound } from "./kit/sound.js";

const app = document.getElementById("app");
const { languages } = await start();

let data = { sections: [], counts: {}, me: "", delete: false };
let section = ""; // the id of the open one, "settings" for the settings
let query = "";
let found = 0;
let file = null; // the open file; {} for a new one
let editing = false;
let asked = 0; // only the last question counts

const config = () => data.sections.find((s) => s.id === section);
const title = (f) => f.values?.[config().title] || t("new_file");
const day = (seconds) => new Intl.DateTimeFormat(settings.language, { day: "2-digit", month: "short", year: "numeric" }).format(new Date(seconds * 1000));
const time = (seconds) => new Intl.DateTimeFormat(settings.language, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(seconds * 1000));

/** A value as a person reads it. */
function shown(field, value) {
  if (value == null || value === "") return h("span.k-muted", null, "–");
  if (field.type === "choice") {
    const option = field.options.find((o) => o.id === value);
    return h(`span.k-chip${option?.tone ? `.is-${option.tone}` : ""}`, null, option?.label ?? value);
  }
  if (field.type === "date") return day(Date.parse(`${value}T12:00:00`) / 1000);
  if (field.type === "number") return number(value);
  return value;
}

// ---- the list ----------------------------------------------------------------------------------------------------------

let list;
const box = h("div.k-scroll.found");
const about = h("p.k-muted.k-small", { role: "status" });

async function load() {
  const mine = ++asked;
  const answer = await post("list", { section, query });
  if (mine !== asked || !list) return;
  if (!answer || answer.problem) return void box.replaceChildren(empty(t(answer?.problem ?? "no_answer"), "", "alert-triangle"));
  found = answer.found;
  data.counts[section] = answer.count;
  list.set(answer.rows, file?.id ?? null);
  about.textContent = found > answer.rows.length ? t("first_of", answer.rows.length, number(found)) : t("files", number(found));
  box.replaceChildren(answer.rows.length ? list.element : empty(t(query ? "nothing_found" : "no_files"), t(query ? "nothing_found_hint" : "no_files_hint"), query ? "search" : config().icon));
  app.querySelectorAll("[data-tile]").forEach((tile) => (tile.querySelector("b").textContent = number(data.counts[tile.dataset.tile] ?? 0)));
}

let timer = 0;
function typed(value) {
  query = value;
  clearTimeout(timer);
  timer = setTimeout(load, 250);
}

function listView() {
  const fields = config().fields.filter((f) => f.list);
  list = table([...fields.map((f) => ({ id: f.id, label: f.label, right: f.type === "number", show: (row) => shown(f, row[f.id]) })), { id: "changed", label: t("changed"), right: true, show: (row) => day(row.changed) }],
    { pick: (row) => open(row.id), by: "changed", up: false });
  load();
  return h("section.k-pane.files", null,
    h("div.k-tiles", null, data.sections.filter((s) => s.count).map((s) => h("div.k-tile", { data: { tile: s.id } }, h("b", null, number(data.counts[s.id] ?? 0)), h("span", null, s.count.label)))),
    h("div.k-line", null, search(t("search"), typed, query), h("button.k-btn.is-go", { type: "button", data: { act: "new" }, onclick: () => { file = {}; editing = true; drawFile(true); } }, icon("plus"), t("new_file"))),
    box, about);
}

// ---- one file -----------------------------------------------------------------------------------------------------------

const side = h("aside.k-pane.k-side.file");
const said = h("p.k-said", { role: "status" });
function say(text, good) {
  said.textContent = text;
  said.className = `k-said ${good ? "is-good" : "is-bad"}`;
  if (text) sound(good ? "success" : "error");
}

async function open(id) {
  const answer = await post("read", { section, id });
  if (!answer || answer.problem) return say(t(answer?.problem ?? "no_answer"), false);
  file = answer;
  editing = false;
  say("", true);
  drawFile();
}

function reading() {
  const fields = config().fields;
  const photo = fields.find((f) => f.type === "picture" && file.values[f.id]);
  const long = fields.filter((f) => f.type === "area" && file.values[f.id]);
  return [
    h("header.k-line", null, photo && h("img.photo", { src: picture(file.values[photo.id]), alt: "", onerror: (e) => e.target.remove() }),
      h("div.is-grow", null, h("h2.k-h2", null, title(file)), h("p.k-muted.k-small", null, `#${file.id}`))),
    h("div.k-scroll.k-stack", null,
      h("dl.k-facts", null, fields.filter((f) => !["area", "picture"].includes(f.type) && f.id !== config().title).flatMap((f) => [h("dt", null, f.label), h("dd", null, shown(f, file.values[f.id]))])),
      long.map((f) => h("section", null, h("h3.k-h3", null, f.label), h("p.long", null, file.values[f.id])))),
    h("p.k-muted.k-small", null, t("signed", file.changedBy, time(file.changed))),
    h("div.k-line", null, h("button.k-btn.is-go.is-grow", { type: "button", data: { act: "edit" }, onclick: () => { editing = true; drawFile(true); } }, icon("pencil"), t("edit")),
      data.delete && h("button.k-btn.is-stop", { type: "button", data: { act: "delete" }, onclick: remove }, icon("trash"), t("delete"))),
    said,
  ];
}

function writing() {
  const values = { ...file.values };
  const inputs = config().fields.map((f, i) => {
    const change = (e) => { values[f.id] = f.type === "number" ? (e.target.value.trim() === "" ? null : Number(e.target.value)) : e.target.value.trim(); };
    const common = { id: `field-${f.id}`, data: i === 0 ? { first: "" } : {}, oninput: change, maxlength: f.type === "number" ? 12 : f.max };
    const value = values[f.id] ?? "";
    if (f.type === "choice") {
      values[f.id] ??= f.options[0].id;
      return h("label.k-field", null, h("span", null, f.label), h("select.k-input", { ...common, onchange: change }, f.options.map((o) => h("option", { value: o.id, selected: o.id === values[f.id] }, o.label))));
    }
    if (f.type === "area") return h("label.k-field", null, h("span", null, f.label), h("textarea.k-input", { ...common, rows: 5, value }));
    return h("label.k-field", null, h("span", null, f.label), h("input.k-input", { ...common, type: f.type === "date" ? "date" : "text", inputmode: f.type === "number" && "numeric", value, spellcheck: "false", autocomplete: "off" }));
  });
  const save = async (event) => {
    event.preventDefault();
    const answer = await post("write", { section, id: file.id, version: file.version, values });
    if (!answer || answer.problem) {
      say(t(answer?.problem ?? "no_answer"), false);
      const wrong = answer?.field && side.querySelector(`#field-${answer.field}`);
      wrong?.setAttribute("aria-invalid", "true");
      return void wrong?.focus();
    }
    file = answer;
    editing = false;
    drawFile();
    say(t("saved"), true);
    load();
    side.querySelector("[data-act=edit]")?.focus();
  };
  return h("form.writing", { novalidate: true, onsubmit: save }, h("h2.k-h2", null, title(file)), h("div.k-scroll.k-stack", null, inputs), said,
    h("div.k-line", null, h("button.k-btn.is-go.is-grow", { type: "submit", data: { act: "save" } }, icon("check"), t("save")), h("button.k-btn", { type: "button", onclick: cancel }, t("cancel"))));
}

function cancel() {
  editing = false;
  if (!file?.id) file = null;
  say("", true);
  drawFile();
  (side.querySelector("button") ?? app.querySelector("[data-act=new]")).focus();
}

async function remove() {
  if (!(await ask({ title: t("delete_file", title(file)), text: t("delete_text"), yes: t("delete"), danger: true }))) return;
  const answer = await post("delete", { section, id: file.id });
  if (answer?.problem) return say(t(answer.problem), false);
  file = null;
  drawFile();
  load();
}

function drawFile(focus = false) {
  side.replaceChildren(...(!file ? [empty(t("nothing_open"), t("nothing_open_hint"), "file-text")] : editing ? [writing()] : reading()));
  if (focus) side.querySelector("[data-first]")?.focus();
}

// ---- the window ------------------------------------------------------------------------------------------------------------

const names = () => [...data.sections.map((s) => ({ id: s.id, label: s.label, icon: s.icon })), { id: "settings", label: t("settings"), icon: "settings" }];

function draw() {
  const inside = section === "settings"
    ? h("div.k-split", null, tabs(names(), section, show, true), h("div.k-pane", null, settingsForm(languages, draw)))
    : h("div.k-split.office", null, tabs(names(), section, show, true), listView(), side);
  app.replaceChildren(win({
    title: t("title"), icon: "shield-half", width: "88rem", height: "54rem", side: h("span.k-chip.me", null, icon("user"), data.me),
    body: inside, foot: keys(["Tab", t("move")], ["Enter", t("select")], ["PgDn", t("section")], ["Esc", t("close")]),
  }));
  if (section !== "settings") drawFile();
}

function show(id) {
  section = id;
  query = "";
  file = null;
  editing = false;
  say("", true);
  draw();
  app.querySelector("nav [aria-current]").focus();
}

onStep((step) => {
  const ids = names().map((n) => n.id);
  show(ids[(ids.indexOf(section) + step + ids.length) % ids.length]);
});
onBack(() => {
  if (!editing) return false;
  cancel();
  return true;
});

listen({
  open(sent) {
    data = sent;
    section = data.sections[0].id;
    query = "";
    file = null;
    editing = false;
    app.hidden = false;
    draw();
    sound("open");
    (app.querySelector("input[type=search]") ?? focusFirst())?.focus?.();
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
    list = null;
  },
});

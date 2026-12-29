import { h, icon } from "./kit/dom.js";
import { change, focusFirst, listen, number, onBack, onStep, post, settings, start, t } from "./kit/nui.js";
import { win } from "./kit/parts.js";

const hud = document.getElementById("hud");
const app = document.getElementById("app");
const { languages = [], config } = (await start()) ?? {};

const SAMPLE = { health: 82, armour: 45, hunger: 64, thirst: 22, stress: 38, air: 70, range: 2, heading: 40, street: "Strawberry Ave", crossing: "", area: "Strawberry", speed: 88, unit: "km/h", gear: "3", rpm: 55, fuel: 61, job: "Mechanic", grade: "Recruit", cash: 1250, bank: 48300, id: 12 };
/** What the client script sent last. false means: there is nothing to show. */
const state = { visible: false, map: false };
let arranging = false;

const value = (key) => (arranging && (state[key] === undefined || state[key] === false) ? SAMPLE[key] : state[key]);
const known = (key) => value(key) !== undefined && value(key) !== false;

/** What changed a moment ago: "when it matters" shows it for that long. */
const fresh = new Map();
const moved = {}; // how much the money went up or down, also while its line was hidden
function touch(key) {
  clearTimeout(fresh.get(key));
  fresh.set(key, setTimeout(() => { fresh.delete(key); draw([key]); }, 6000));
}

// ---- what is shown, and when ----------------------------------------------------------------------------------------------

const ITEMS = {
  health: { here: () => known("health"), needed: () => value("health") < 100 },
  armour: { here: () => known("armour"), needed: () => value("armour") > 0 },
  hunger: { here: () => known("hunger"), needed: () => value("hunger") <= 30 },
  thirst: { here: () => known("thirst"), needed: () => value("thirst") <= 30 },
  stress: { here: () => known("stress"), needed: () => value("stress") >= 40 },
  air: { here: () => known("air"), needed: () => value("air") < 100 },
  voice: { here: () => true, needed: () => state.talking || state.radio },
  vehicle: { here: () => known("speed"), needed: () => true },
  compass: { here: () => known("heading"), needed: () => known("speed") },
  street: { here: () => !!value("street"), needed: () => known("speed") },
  job: { here: () => !!value("job"), needed: () => fresh.has("job") },
  cash: { here: () => known("cash"), needed: () => fresh.has("cash") },
  bank: { here: () => known("bank"), needed: () => fresh.has("bank") },
  id: { here: () => known("id"), needed: () => false },
};
const mode = (item) => settings.show?.[item] ?? config?.show?.[item] ?? "always";
const shown = (item) => ITEMS[item].here() && (arranging || mode(item) === "always" || (mode(item) === "needed" && ITEMS[item].needed()));

// ---- the parts of it ------------------------------------------------------------------------------------------------------------

const ICON = { health: "heart", armour: "shield", hunger: "tools-kitchen-2", thirst: "droplet", stress: "brain", air: "lungs" };

function vital(name) {
  const fill = h("i");
  const number = h("output");
  const root = h(`div.vital.${name}`, null, icon(ICON[name]), h("div.k-bar", null, fill), number);
  return { root, draw() {
    fill.style.setProperty("--v", String(value(name)));
    number.textContent = value(name);
    if (name === "health") root.classList.toggle("low", value(name) <= 25);
  } };
}

function need(name, isLow, className = "div.need") {
  const root = h(className, null, h("i"), icon(ICON[name]));
  return { root, draw() {
    root.style.setProperty("--level", `${value(name)}%`);
    root.classList.toggle("low", isLow(value(name)));
  } };
}

function voice() {
  const ranges = [1, 2, 3].map(() => h("i"));
  const mouth = icon("microphone");
  const radio = icon("radio");
  const root = h("div.voice.k-plate", null, mouth, radio, ranges);
  return { root, draw() {
    root.classList.toggle("talking", !!state.talking);
    root.classList.toggle("radio", !!state.radio);
    mouth.toggleAttribute("hidden", !!state.radio);
    radio.toggleAttribute("hidden", !state.radio);
    ranges.forEach((bar, i) => {
      bar.hidden = !known("range") || !!state.radio;
      bar.classList.toggle("on", i < value("range"));
    });
  } };
}

const DEGREE = 0.2; // rem
function compass() {
  const tape = h("div.tape");
  const names = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  for (let at = -75; at < 435; at += 15) { // a little more than once around, so both ends are always covered
    const style = { left: `${at * DEGREE}rem` };
    const name = names[(((at + 360) % 360) / 45)];
    tape.append(name ? h(name.length === 1 ? "span.main" : "span", { style }, name) : h("i", { style }));
  }
  let last = 0;
  return { root: h("div.compass.k-plate", { "aria-hidden": "true" }, tape), draw() {
    const heading = value("heading");
    tape.style.transition = Math.abs(heading - last) > 180 ? "none" : ""; // past north the tape starts again
    tape.style.transform = `translateX(${-heading * DEGREE}rem)`;
    last = heading;
  } };
}

function street() {
  const name = h("strong");
  const area = h("span");
  return { root: h("div.blade.k-plate", null, name, area), draw() {
    name.textContent = value("street");
    area.textContent = [value("area"), value("crossing") && t("at", value("crossing"))].filter(Boolean).join(" ");
  } };
}

function vehicle() {
  const unit = h("small");
  const speed = h("output");
  const gear = h("div.gear");
  const level = h("span");
  const fuel = h("div.fuel.k-plate", null, icon("gas-station"), level);
  const engine = h("div.need.low.engine", null, h("i"), icon("engine"));
  const belt = h("div.need.low.belt", null, h("i"), icon("seat-belt"));
  const rpm = h("div.rpm");
  const root = h("div.group.vehicle", { data: { group: "vehicle" } }, h("div.lamps", null, belt, engine), fuel, h("div.speed.k-plate", null, gear, unit, speed), rpm);
  return { root, draw() {
    unit.textContent = value("unit");
    speed.textContent = value("speed");
    gear.textContent = value("gear") || "";
    fuel.hidden = !known("fuel");
    level.textContent = value("fuel");
    fuel.classList.toggle("low", value("fuel") <= 15);
    engine.hidden = !state.broken;
    belt.hidden = !state.unbelted;
    gear.hidden = rpm.hidden = !known("gear");
    rpm.style.setProperty("--rpm", `${value("rpm")}%`);
    rpm.classList.toggle("red", value("rpm") >= 90);
  } };
}

const FACTS = { job: "briefcase", cash: "cash", bank: "building-bank", id: "id" };
function fact(name) {
  const text = h("strong");
  const small = h("small");
  const root = h(`div.fact.${name}`, null, small, text, icon(FACTS[name]));
  return { root, draw() {
    const now = value(name);
    const money = name === "cash" || name === "bank";
    text.textContent = money ? (config?.currency ?? "$%s").replace("%s", number(now)) : String(now);
    if (name === "job") small.textContent = value("grade") || "";
    if (money && moved[name]) {
      small.textContent = `${moved[name] > 0 ? "+" : "\u2212"}${number(Math.abs(moved[name]))}`;
      small.className = moved[name] > 0 ? "more" : "less";
    }
    small.hidden = name !== "job" && !fresh.has(name);
  } };
}

const parts = {
  health: vital("health"),
  armour: vital("armour"),
  hunger: need("hunger", (v) => v <= 30),
  thirst: need("thirst", (v) => v <= 30),
  stress: need("stress", (v) => v >= 60),
  air: need("air", (v) => v <= 30),
  voice: voice(),
  compass: compass(),
  street: street(),
  vehicle: vehicle(),
  job: fact("job"),
  cash: fact("cash"),
  bank: fact("bank"),
  id: fact("id"),
};
const vitals = h("div.vitals.k-plate", null, parts.health.root, parts.armour.root);
const needs = h("div.needs", null, ["hunger", "thirst", "stress", "air", "voice"].map((n) => parts[n].root));
const groups = {
  status: h("section.group.status", { data: { group: "status" } }, needs, vitals),
  place: h("section.group.place", { data: { group: "place" } }, parts.compass.root, parts.street.root),
  vehicle: parts.vehicle.root,
  person: h("section.group.person.k-plate", { data: { group: "person" } }, Object.keys(FACTS).map((name) => parts[name].root)),
};
hud.append(...Object.values(groups));

/** What has to be drawn again when a value changes. */
const PARTS = { range: "voice", talking: "voice", radio: "voice", heading: "compass", street: "street", crossing: "street", area: "street", speed: "vehicle", unit: "vehicle", gear: "vehicle", rpm: "vehicle", fuel: "vehicle", broken: "vehicle", unbelted: "vehicle", grade: "job" };

/** @param {Iterable<string>} [items] */
function draw(items = Object.keys(ITEMS)) {
  hud.hidden = !state.visible;
  for (const item of items) {
    const visible = shown(item);
    parts[item].root.hidden = !visible;
    if (visible) parts[item].draw();
  }
  vitals.hidden = !shown("health") && !shown("armour");
  groups.person.hidden = !Object.keys(FACTS).some(shown);
  needs.hidden = !["hunger", "thirst", "stress", "air", "voice"].some(shown);
}

// ---- where it is ------------------------------------------------------------------------------------------------------------

/** The part of the screen signs may use, in pixels. */
function safe() {
  const wide = Math.min(innerWidth, (innerHeight * 16) / 9);
  const edge = state.edge ?? 0.025;
  return { left: (innerWidth - wide) / 2 + wide * edge, top: innerHeight * edge, width: wide * (1 - 2 * edge), height: innerHeight * (1 - 2 * edge) };
}

/** Places are the middle of a group in parts of the safe area, so they fit every screen. */
function place() {
  const area = safe();
  hud.style.setProperty("--edge", String(state.edge ?? 0.025));
  hud.classList.toggle("on-map", !!state.map);
  if (state.map) for (const key of ["x", "y", "w"]) hud.style.setProperty(`--map-${key}`, String(state.map[key]));
  for (const [name, group] of Object.entries(groups)) {
    const at = settings.places?.[name];
    group.classList.toggle("moved", !!at);
    group.style.left = at ? `${area.left + at.x * area.width}px` : "";
    group.style.top = at ? `${area.top + at.y * area.height}px` : "";
  }
}

/** Moves a group so that its middle is at x, y in pixels, but never out of the safe area. */
function put(name, x, y) {
  const area = safe();
  const { width, height } = groups[name].getBoundingClientRect();
  const within = (at, start, length, size) => Math.min(Math.max((at - start) / length, size / 2 / length), 1 - size / 2 / length);
  settings.places = { ...settings.places, [name]: { x: within(x, area.left, area.width, width), y: within(y, area.top, area.height, height) } };
  place();
}

const middle = (group) => {
  const box = group.getBoundingClientRect();
  return [box.left + box.width / 2, box.top + box.height / 2];
};

const PUSH = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1], left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };
for (const [name, group] of Object.entries(groups)) {
  let grip = null; // from the pointer to the middle of the group
  group.addEventListener("pointerdown", (event) => {
    if (!arranging) return;
    const [x, y] = middle(group);
    grip = [x - event.clientX, y - event.clientY];
    group.setPointerCapture(event.pointerId);
  });
  group.addEventListener("pointermove", (event) => grip && put(name, event.clientX + grip[0], event.clientY + grip[1]));
  group.addEventListener("pointerup", () => {
    if (grip) change({ places: settings.places });
    grip = null;
  });
  const push = (event, key, far) => {
    if (!arranging || !PUSH[key]) return;
    event.preventDefault();
    event.stopPropagation();
    const [x, y] = middle(group);
    const step = (innerHeight / 100) * (far ? 5 : 1);
    put(name, x + PUSH[key][0] * step, y + PUSH[key][1] * step);
    change({ places: settings.places });
  };
  group.addEventListener("keydown", (event) => push(event, event.key, event.shiftKey));
  group.addEventListener("pad", (event) => push(event, event.detail, false));
}
window.addEventListener("resize", place);

// ---- the settings window ------------------------------------------------------------------------------------------------------

const option = (id, label, chosen) => h("option", { value: id, selected: id === chosen }, label);
const row = (label, control) => h("label.choice", null, label, control);

function drawSettings() {
  const size = h("output", null, `${Math.round(settings.scale * 100)} %`);
  app.className = "k-stage";
  app.replaceChildren(win({ title: t("title"), icon: "adjustments", width: "46rem", body: h("div.choices.k-scroll", null,
    Object.keys(ITEMS).map((item) => row(t(item), h("select.k-input", { data: { item }, onchange: (e) => change({ show: { ...settings.show, [item]: e.target.value } }) },
      ["always", "needed", "never"].map((id) => option(id, t(id), mode(item)))))),
    h("hr"),
    row(t("unit"), h("select.k-input", { onchange: (e) => change({ unit: e.target.value }) },
      option("auto", t("auto"), settings.unit ?? "auto"), option("kmh", "km/h", settings.unit), option("mph", "mph", settings.unit))),
    row(t("language"), h("select.k-input", { onchange: (e) => change({ language: e.target.value }).then(drawSettings) }, languages.map((l) => option(l.id, l.label, settings.language)))),
    row(h("span", null, t("scale"), " ", size), h("input.k-range", { type: "range", min: 0.8, max: 1.3, step: 0.05, value: settings.scale, "aria-label": t("scale"),
      oninput: (e) => (size.textContent = `${Math.round(e.target.value * 100)} %`), onchange: (e) => change({ scale: Number(e.target.value) }) })),
    h("label.k-switch", null, h("span", null, t("calm")), h("input", { type: "checkbox", role: "switch", checked: settings.calm, onchange: (e) => change({ calm: e.target.checked }) }))),
  foot: h("div.k-line.end", null,
    h("button.k-btn", { type: "button", onclick: reset }, t("reset")),
    h("button.k-btn.is-go", { type: "button", data: { first: "" }, onclick: () => arrange(true) }, t("arrange"))) }));
  focusFirst();
}

async function reset() {
  await change({ show: undefined, places: undefined, unit: undefined, scale: 1 });
  if (arranging) groups.status.focus();
  else drawSettings();
}

/** Shows everything with sample values and lets the player move them. */
function arrange(on) {
  arranging = on;
  hud.classList.toggle("arranging", on);
  for (const [name, group] of Object.entries(groups)) {
    if (on) Object.entries({ tabindex: "0", role: "group", "aria-label": t(`group_${name}`) }).forEach(([key, text]) => group.setAttribute(key, text));
    else ["tabindex", "role", "aria-label"].forEach((key) => group.removeAttribute(key));
  }
  draw();
  if (!on) return drawSettings();
  app.className = "";
  app.replaceChildren(h("div.toolbar.k-plate", null, h("span", null, t("arrange_hint")),
    h("button.k-btn", { type: "button", onclick: reset }, t("reset")), h("button.k-btn.is-go", { type: "button", onclick: () => arrange(false) }, t("done"))));
  groups.status.focus();
}

onBack(() => {
  if (!arranging) return false;
  arrange(false);
  return true;
});
onStep((step) => {
  if (!arranging) return;
  const all = Object.values(groups);
  all[(all.indexOf(document.activeElement) + step + all.length) % all.length].focus();
});

window.addEventListener("settings", () => {
  place();
  draw();
});

listen({
  hud(values) {
    for (const key of ["job", "cash", "bank"]) if (key in values && known(key) && values[key] !== state[key]) {
      if (key !== "job") moved[key] = values[key] - state[key];
      touch(key);
    }
    Object.assign(state, values);
    if ("map" in values || "edge" in values) place();
    if ("visible" in values || "speed" in values) draw();
    else draw(new Set(Object.keys(values).map((key) => PARTS[key] ?? key).filter((key) => key in ITEMS)));
  },
  open() {
    app.hidden = false;
    drawSettings();
  },
  close() {
    if (arranging) arrange(false);
    app.hidden = true;
    app.replaceChildren();
  },
});

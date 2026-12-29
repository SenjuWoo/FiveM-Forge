// The parts pages are put together from. Each returns an element; what they look like is in kit.css and look.css.
// @ts-check
import { h, icon, svg } from "./dom.js";
import { change, number, post, settings, t } from "./nui.js";
import { sound } from "./sound.js";

/** @typedef {Node | string | number | null | undefined | false} Child */

/**
 * A window with a title, a way out, a body and a line at the bottom.
 * @param {{ title: string, sub?: string, icon?: string, side?: Child | Child[], body: Child | Child[], foot?: Child | Child[], width?: string, height?: string, role?: string, about?: string, close?: (() => void) | false }} what
 */
export function win({ title, sub, icon: name, side, body, foot, width, height, role = "dialog", about, close = () => void post("close") }) {
  return h("main.k-win", { role, "aria-modal": "true", "aria-labelledby": "title", "aria-describedby": about, style: { "--w": width, "--h": height } },
    h("header.k-head", null, name && icon(name),
      h("div.k-title", null, h("h1", { id: "title" }, title), sub && h("p", null, sub)),
      side,
      close && h("button.k-x", { type: "button", "aria-label": t("close"), onclick: close }, icon("x"))),
    body,
    foot && h("footer.k-foot", null, foot));
}

/**
 * Sections of a window. `current` is the id of the open one.
 * @param {{ id: string, label: string, icon?: string, count?: number }[]} list
 * @param {string} current
 * @param {(id: string) => void} pick
 * @param {boolean} [column] one below the other
 */
export function tabs(list, current, pick, column = false) {
  return h(`nav.k-tabs${column ? ".is-col" : ""}`, null, list.map((tab) =>
    h("button.k-tab", { type: "button", "aria-current": tab.id === current && "page", data: { tab: tab.id }, onclick: () => pick(tab.id) },
      tab.icon && icon(tab.icon), h("span", null, tab.label), tab.count != null && h("span.k-count", null, number(tab.count)))));
}

const HUES = ["#c0563f", "#c98a2e", "#8a9a3c", "#3f9367", "#2f8f9d", "#4a78c4", "#7a62c9", "#b0559a", "#7d8791", "#a8794f"];

/** The same colour for the same word, every time.
 * @param {string} word */
export const hue = (word) => HUES[[...word].reduce((sum, letter) => (sum * 31 + letter.charCodeAt(0)) >>> 0, 7) % HUES.length];

/** nui:// is an address only the game knows; a browser on your PC does not.
 * @param {string} path */
export const picture = (path) => path.replace(/^nui:\/\/([^/]+)/, "https://cfx-nui-$1");

/** The picture of a thing on a lit plate; without a picture an icon, so a list never has holes.
 * @param {{ image?: string | null, icon?: string, name: string, hue?: string }} thing */
export function art(thing) {
  const plate = h("div.k-art", { "aria-hidden": "true", style: { "--hue": thing.hue ?? hue(thing.name) } });
  if (!thing.image) return plate.append(icon(thing.icon ?? "package")), plate;
  plate.append(h("img", { src: picture(thing.image), alt: "", loading: "lazy", onerror: () => plate.replaceChildren(icon(thing.icon ?? "package")) }));
  return plate;
}

/** @param {number} value 0 to 100
 * @param {string} [colour] */
export const bar = (value, colour) => h("span.k-bar", null, h("i", { style: { "--v": Math.max(0, Math.min(100, value)), "--c": colour } }));

/** @param {string} label
 * @param {(value: string) => void} typed
 * @param {string} [value] */
export const search = (label, typed, value = "") => h("div.k-search", null, icon("search"),
  h("input.k-input", { type: "search", placeholder: label, "aria-label": label, value, spellcheck: "false", oninput: (/** @type {any} */ e) => typed(e.target.value) }));

/** @param {string} title
 * @param {string} [hint]
 * @param {string} [name] */
export const empty = (title, hint, name) => h("div.k-empty", null, name && icon(name), h("strong", null, title), hint && h("span", null, hint));

/**
 * A table whose heads sort and whose rows can be picked.
 * @template {Record<string, any>} Row
 * @param {{ id: string, label: string, right?: boolean, sort?: boolean, show?: (row: Row) => Child }[]} columns
 * @param {{ pick?: (row: Row) => void, key?: string, by?: string, up?: boolean }} [options]
 */
export function table(columns, { pick, key = "id", by = columns[0].id, up = true } = {}) {
  /** @type {Row[]} */
  let rows = [];
  /** @type {any} */
  let on = null;
  const heads = columns.map((c) => h(c.right ? "th.is-right" : "th", { scope: "col", data: { by: c.id } }, c.sort === false ? c.label
    : h("button", { type: "button", onclick: () => { up = by === c.id ? !up : true; by = c.id; draw(); } }, h("span", null, c.label), icon("arrow-down"))));
  const body = h("tbody");
  const element = h("table.k-table", null, h("thead", null, h("tr", null, heads)), body);

  function draw() {
    for (const head of heads) head.dataset.by === by ? head.setAttribute("aria-sort", up ? "ascending" : "descending") : head.removeAttribute("aria-sort");
    const sorted = [...rows].sort((a, b) => (typeof a[by] === "string" ? a[by].localeCompare(b[by]) : (a[by] ?? 0) - (b[by] ?? 0)) * (up ? 1 : -1));
    body.replaceChildren(...sorted.map((row) => {
      const go = pick && (() => { on = row[key]; draw(); pick(row); });
      return h(row[key] === on ? "tr.is-on" : "tr", { tabindex: go && 0, "aria-selected": go && String(row[key] === on), data: { key: row[key] }, onclick: go, onkeydown: go && ((/** @type {KeyboardEvent} */ e) => e.key === "Enter" && go()) },
        columns.map((c) => h(c.right ? "td.is-right.k-num" : "td", null, c.show ? c.show(row) : row[c.id])));
    }));
  }
  return { element, /** @param {Row[]} list @param {any} [chosen] */ set(list, chosen = on) { [rows, on] = [list, chosen]; draw(); } };
}

/** A round picture, or the first letter on a colour that follows from the name. @param {string} name @param {string} [image] */
export function face(name, image) {
  let sum = 0;
  for (const letter of name) sum = (sum * 31 + /** @type {number} */ (letter.codePointAt(0))) % 360;
  return h("span.k-face", { style: { "--hue": sum }, "aria-hidden": "true" }, image ? h("img", { src: image, alt: "" }) : [...name][0]?.toUpperCase());
}

/** @param {{ min: number, max: number, value: number, label: string, changed: (value: number) => void }} what */
export function stepper({ min, max, value, label, changed }) {
  const shown = h("output", null, number(value));
  const buttons = [-1, 1].map((by) => h("button.k-btn.is-icon", { type: "button", "aria-label": `${label} ${by > 0 ? "+" : "−"}1`, onclick: () => set(value + by) }, icon(by > 0 ? "plus" : "minus")));
  function set(/** @type {number} */ next) {
    value = Math.max(min, Math.min(max, next));
    shown.textContent = number(value);
    [buttons[0].disabled, buttons[1].disabled] = [value <= min, value >= max];
    changed(value);
  }
  [buttons[0].disabled, buttons[1].disabled] = [value <= min, value >= max];
  buttons[0].title = t("least");
  buttons[1].title = t("most");
  return h("div.k-stepper", null, buttons[0], shown, buttons[1]);
}

/**
 * Asks before something that cannot be taken back. Resolves with true or false.
 * @param {{ title: string, text?: string, yes: string, no?: string, danger?: boolean }} what
 * @returns {Promise<boolean>}
 */
export function ask({ title, text, yes, no = t("no"), danger = false }) {
  return new Promise((done) => {
    const before = /** @type {HTMLElement | null} */ (document.activeElement);
    const end = (/** @type {boolean} */ value) => {
      cover.remove();
      behind.forEach((el) => { el.inert = false; });
      before?.focus();
      done(value);
    };
    const safe = h("button.k-btn", { type: "button", onclick: () => end(false) }, no);
    const cover = h("div.k-cover", { "aria-modal": "true", role: "alertdialog", "aria-labelledby": "ask", onkeydown: (/** @type {KeyboardEvent} */ e) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      e.preventDefault();
      end(false);
    } }, h("div.k-ask", null, h("h2.k-h2", { id: "ask" }, title), text && h("p.k-muted", null, text),
      h("div.k-line", null, safe, h(danger ? "button.k-btn.is-stop" : "button.k-btn.is-go", { type: "button", onclick: () => end(true) }, yes))));
    const behind = /** @type {HTMLElement[]} */ ([...document.body.children]).filter((el) => !el.inert && el.tagName !== "SCRIPT");
    behind.forEach((el) => { el.inert = true; }); // Tab stays in the question
    document.body.append(cover);
    safe.focus(); // Enter by mistake must not sell the house
  });
}

/** @type {any} */
let shelf;
const TONES = { good: "check", bad: "alert-triangle", warn: "alert-circle", info: "info-circle" };

/**
 * A message at the edge that leaves by itself.
 * @param {{ title?: string, text: string, tone?: "good" | "bad" | "warn" | "info", icon?: string, image?: string, time?: number, quiet?: boolean }} what
 */
export function toast({ title, text, tone = "info", icon: name, image, time = 5000, quiet }) {
  shelf ??= document.body.appendChild(h("div.k-toasts", { role: "status" }));
  const element = h(`div.k-toast.is-${tone}`, { style: { "--time": `${time}ms` } },
    image ? h("div.k-badge", null, h("img", { src: picture(image), alt: "" })) : h("div.k-badge", null, icon(name ?? TONES[tone])),
    h("div", null, title && h("strong", null, title), h("p", null, text)),
    h("span.k-bar", { "aria-hidden": "true" }, h("i")));
  shelf.append(element);
  while (shelf.children.length > 5) shelf.firstChild.remove();
  if (!quiet) sound({ good: "success", bad: "error" }[tone] ?? "notify");
  setTimeout(() => {
    element.classList.add("is-leaving");
    setTimeout(() => element.remove(), 180);
  }, time);
}

/**
 * Bars or a line for a few numbers: sales of a week, laps, prices.
 * @param {{ values: number[], labels: string[], label: string, kind?: "bars" | "line", show?: (value: number) => string }} what
 */
export function chart({ values, labels, label, kind = "bars", show = number }) {
  const W = 640, H = 240, foot = 28, head = 26;
  const top = Math.max(1, ...values) * 1.05;
  const step = W / values.length;
  const x = (/** @type {number} */ i) => step * (i + 0.5);
  const y = (/** @type {number} */ v) => head + (H - head - foot) * (1 - v / top);
  const highest = values.indexOf(Math.max(...values));
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("");
  return h("figure.k-chart", { role: "img", "aria-label": `${label}: ${values.map((v, i) => `${labels[i]} ${show(v)}`).join(", ")}` },
    svg("svg", { viewBox: `0 0 ${W} ${H}`, "aria-hidden": "true" },
      [0, 0.5, 1].map((share) => svg("line", { class: "k-chart-line", x1: 0, x2: W, y1: y(top * share / 1.05), y2: y(top * share / 1.05) })),
      kind === "line" ? [svg("path", { class: "k-chart-area", d: `${line}L${x(values.length - 1)} ${H - foot}L${x(0)} ${H - foot}Z` }), svg("path", { class: "k-chart-path", d: line })]
        : values.map((v, i) => svg("rect", { class: i === highest ? "k-chart-bar is-on" : "k-chart-bar", x: x(i) - step * 0.31, y: y(v), width: step * 0.62, height: Math.max(2, H - foot - y(v)), rx: 3 })),
      values.map((v, i) => [svg("text", { class: "k-chart-text", x: x(i), y: H - 8 }, labels[i]),
        (kind === "bars" ? values.length <= 8 : i === highest || i === values.length - 1) && svg("text", { class: "k-chart-value", x: x(i), y: y(v) - 8 }, show(v))]).flat()));
}

/** Size, language, sound and movement, the same in every page. `redraw` runs after the language has changed.
 * @param {{ id: string, label: string }[]} languages
 * @param {() => void} redraw */
export function settingsForm(languages, redraw) {
  const shown = h("output.k-num", null, `${Math.round(settings.scale * 100)} %`);
  const toggle = (/** @type {"calm" | "sound"} */ name, /** @type {boolean} */ on) => h("label.k-switch", null,
    h("span", null, t(name), h("span.k-hint", { style: { display: "block" } }, t(`${name}_hint`))),
    h("input", { type: "checkbox", role: "switch", checked: on, onchange: (/** @type {any} */ e) => change({ [name]: e.target.checked }) }));
  return h("div.k-stack.k-settings", { style: { "--gap": "1.5rem", "max-width": "30rem" } },
    h("label.k-field", null, h("span", null, t("scale"), shown),
      h("input.k-range", { type: "range", min: 0.8, max: 1.3, step: 0.05, value: settings.scale, "aria-label": t("scale"),
        oninput: (/** @type {any} */ e) => (shown.textContent = `${Math.round(e.target.value * 100)} %`),
        onchange: (/** @type {any} */ e) => change({ scale: Number(e.target.value) }) })),
    toggle("sound", settings.sound !== false),
    toggle("calm", settings.calm),
    h("label.k-field", null, h("span", null, t("language")),
      h("select.k-input", { onchange: (/** @type {any} */ e) => change({ language: e.target.value }).then(redraw) },
        languages.map((l) => h("option", { value: l.id, selected: l.id === settings.language }, l.label)))));
}

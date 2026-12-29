// The bridge between this page and the client script, and what every page needs: texts, scale, keyboard and controller.
// @ts-check

/** @typedef {{ scale: number, calm: boolean, language: string, sound?: boolean }} Settings */

const root = document.documentElement;

/** Whose page this is. FiveM defines the function in the page itself, not in a page inside a page, as the apps of a phone are. */
const resource = () => /** @type {any} */ (window).GetParentResourceName?.() ?? location.hostname.replace(/^cfx-nui-/, "");

/**
 * Calls RegisterNUICallback(name) of the client script. Resolves with what the script gives to cb(), or null when it
 * refuses, answers nothing for ten seconds, or is gone: a page must never wait forever.
 * @param {string} name
 * @param {unknown} [data]
 * @returns {Promise<any>}
 */
export async function post(name, data = {}) {
  try {
    const response = await fetch(`https://${resource()}/${name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
      signal: AbortSignal.timeout(10_000),
    });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

/** @type {Set<Record<string, (data: any) => void>>} */
const listeners = new Set();
/** Messages nobody handles yet: the script may send one while the page still loads its texts.
 * @type {{ action: string, data: any }[]} */
let early = [];

/** @param {{ action: string, data: any }} message */
function deliver({ action, data }) {
  let handled = false;
  for (const actions of [...listeners]) {
    if (!Object.hasOwn(actions, action)) continue;
    actions[action](data ?? {});
    handled = true;
  }
  return handled;
}

window.addEventListener("message", ({ data }) => {
  if (typeof data?.action === "string" && !deliver(data)) early = [...early.slice(-19), data];
});

/**
 * Handles SendNUIMessage({ action = name, data = ... }). Returns a function that stops listening.
 * @param {Record<string, (data: any) => void>} actions
 */
export function listen(actions) {
  listeners.add(actions);
  const missed = early;
  early = [];
  early.push(...missed.filter((message) => !deliver(message)));
  return () => void listeners.delete(actions);
}

// ---- texts ---------------------------------------------------------------------------------------------------------

/** @type {Record<string, string>} */
let texts = {};

/** @param {string} language */
async function read(language) {
  const response = await fetch(`/locales/${language}.json`);
  return response.ok ? response.json() : {};
}

/** A text from locales/, with %s and %d filled in from left to right. A missing text shows its key.
 * @param {string} key
 * @param {...(string | number)} values */
export function t(key, ...values) {
  return (texts[key] ?? key).replace(/%[sd]/g, () => String(values.shift() ?? ""));
}

const numbers = () => new Intl.NumberFormat(settings.language);
/** @param {number} value */
export const number = (value) => numbers().format(value);

// ---- settings --------------------------------------------------------------------------------------------------------

/** @type {Settings} */
export let settings = { scale: 1, calm: false, language: "en" };

function show() {
  root.style.setProperty("--ui-scale", String(settings.scale));
  root.classList.toggle("calm", settings.calm);
  root.lang = settings.language;
  window.dispatchEvent(new Event("settings"));
}

/** Changes settings and lets the client script store them for this player.
 * @param {Partial<Settings>} values */
export async function change(values) {
  if (values.language) texts = { ...(await read("en")), ...(await read(values.language)) };
  const scale = Math.min(1.3, Math.max(0.8, Math.round((values.scale ?? settings.scale) * 20) / 20));
  settings = { ...settings, ...values, scale };
  show();
  post("settings", settings);
}

/** One colour of your own for the things to press, with letters on it that can be read.
 * @param {string} colour "#ff5a1f" */
function paint(colour) {
  const [r, g, b] = [1, 3, 5].map((i) => (parseInt(colour.slice(i, i + 2), 16) / 255) ** 2.2);
  if (![r, g, b].every(Number.isFinite)) return;
  root.style.setProperty("--accent", colour);
  root.style.setProperty("--accent-up", colour);
  root.style.setProperty("--on-accent", 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.18 ? "#101214" : "#ffffff");
}

/** Asks the client script for the settings, loads the texts, and tells the script that messages can come now.
 * @returns {Promise<any>} what the script adds */
export async function start() {
  const loaded = (await post("ready", { inside: window.parent !== window.top, screen: new URLSearchParams(location.search).get("screen") ?? undefined })) ?? {}; // inside: shown by a phone; screen: by a thing in the world
  settings = { ...settings, ...loaded.settings };
  if (loaded.accent) paint(loaded.accent);
  texts = await read("en");
  if (settings.language !== "en") texts = { ...texts, ...(await read(settings.language)) };
  show();
  await document.fonts.ready;
  return loaded;
}

// ---- keyboard and controller -----------------------------------------------------------------------------------------

const CONTROLS = "button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex='0']";

/** @param {Element} e */
const visible = (e) => e.getClientRects().length > 0 && getComputedStyle(e).visibility === "visible";
/** The dialog on top, or the whole page. */
const layer = () => [...document.querySelectorAll("[aria-modal=true]")].filter(visible).at(-1) ?? document.body;
const controls = () => /** @type {HTMLElement[]} */ ([...layer().querySelectorAll(CONTROLS)]).filter(visible);

/** Focuses the element marked with data-first, else the first control. */
export function focusFirst() {
  const list = controls();
  (list.find((e) => "first" in e.dataset) ?? list[0])?.focus();
}

/** Moves the focus to the nearest control in a direction.
 * @param {"up" | "down" | "left" | "right"} direction */
function move(direction) {
  const from = /** @type {HTMLElement} */ (document.activeElement);
  if (!from || from === document.body) return focusFirst();
  const a = from.getBoundingClientRect();
  const sideways = direction === "left" || direction === "right";
  const forward = direction === "right" || direction === "down" ? 1 : -1;
  let best = null;
  let least = Infinity;
  for (const control of controls()) {
    if (control === from) continue;
    const b = control.getBoundingClientRect();
    const ahead = sideways ? (forward > 0 ? b.left - a.right : a.left - b.right) : forward > 0 ? b.top - a.bottom : a.top - b.bottom;
    if (ahead < -4) continue;
    const aside = sideways ? Math.max(0, b.top - a.bottom, a.top - b.bottom) : Math.max(0, b.left - a.right, a.left - b.right);
    const centre = sideways ? Math.abs(b.top + b.height / 2 - a.top - a.height / 2) : Math.abs(b.left + b.width / 2 - a.left - a.width / 2);
    const distance = Math.max(0, ahead) + aside * 4 + centre * 0.1;
    if (distance < least) [best, least] = [control, distance];
  }
  best?.focus();
  best?.scrollIntoView({ block: "nearest" });
}

/** @type {(() => boolean)[]} */
const layers = [];

/** Runs fn when the player goes back. fn returns true when it handled it (closed a dialog, left a view).
 * @param {() => boolean} fn */
export function onBack(fn) {
  layers.push(fn);
  return () => void layers.splice(layers.indexOf(fn), 1);
}

export function back() {
  if (![...layers].reverse().some((fn) => fn())) post("close");
}

/** @type {Set<(step: 1 | -1) => void>} */
const steppers = new Set();

/** Runs fn with 1 or -1 when the player asks for the next or previous section: Page Down and Page Up, RB and LB.
 * @param {(step: 1 | -1) => void} fn */
export function onStep(fn) {
  steppers.add(fn);
  return () => void steppers.delete(fn);
}

/** @param {1 | -1} step */
const go = (step) => steppers.forEach((fn) => fn(step));

window.addEventListener("keydown", (event) => {
  const { key, target } = event;
  if (!controls().length) return;
  const field = /** @type {HTMLInputElement} */ (target);
  const typing = field.matches?.("textarea, select, input:not([type=checkbox], [type=radio], [type=range])");
  const slider = field.type === "range";

  if (key === "Escape") back();
  else if (key === "PageDown" || key === "PageUp") go(key === "PageDown" ? 1 : -1);
  else if (event.ctrlKey && (key === "+" || key === "=" || key === "-")) change({ scale: settings.scale + (key === "-" ? -0.05 : 0.05) });
  else if (key.startsWith("Arrow") && !(typing && (key === "ArrowLeft" || key === "ArrowRight" || field.matches("textarea, select"))) && !(slider && (key === "ArrowLeft" || key === "ArrowRight"))) {
    move(/** @type {any} */ (key.slice(5).toLowerCase()));
  } else if (key === "Tab") {
    // The focus stays in the page, and in the dialog on top.
    const list = controls();
    const edge = event.shiftKey ? list[0] : list.at(-1);
    if (document.activeElement !== edge && list.includes(/** @type {HTMLElement} */ (document.activeElement))) return;
    (event.shiftKey ? list.at(-1) : list[0])?.focus();
  } else return;
  event.preventDefault();
});

/** A value set from here fires no event of its own.
 * @param {HTMLElement} control */
function tell(control) {
  control.dispatchEvent(new Event("input", { bubbles: true }));
  control.dispatchEvent(new Event("change", { bubbles: true }));
}

// The client script reads the controller and sends { action = 'pad', data = 'down' }.
listen({
  pad(key) {
    const active = document.activeElement;
    const sideways = key === "left" || key === "right";
    if (key === "accept") /** @type {HTMLElement | null} */ (active)?.click();
    else if (key === "back") back();
    else if (key === "next" || key === "previous") go(key === "next" ? 1 : -1);
    else if (sideways && active instanceof HTMLInputElement && active.type === "range") {
      key === "left" ? active.stepDown() : active.stepUp();
      tell(active);
    } else if (sideways && active instanceof HTMLSelectElement) {
      const index = active.selectedIndex + (key === "left" ? -1 : 1);
      if (index < 0 || index >= active.options.length) return;
      active.selectedIndex = index;
      tell(active);
    } else if (active?.dispatchEvent(new CustomEvent("pad", { detail: key, bubbles: true, cancelable: true })) ?? true) move(key); // an element may take the direction itself
  },
});

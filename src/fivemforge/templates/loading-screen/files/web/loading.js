import { CONFIG } from "./config.js";
import { h, icon } from "./kit/dom.js";

/** What server.lua handed over: { name, online, slots }. Empty when the page is opened in a browser. */
const guest = window.nuiHandoverData ?? {};

// ---- texts ------------------------------------------------------------------------------------------------------------------

const wanted = [...(window.nuiSystemLanguages ?? navigator.languages)].map((l) => l.slice(0, 2).toLowerCase());
const language = wanted.find((l) => CONFIG.languages.includes(l)) ?? CONFIG.language;
const texts = await fetch(`../locales/${language}.json`).then((r) => r.json());
const t = (key, ...values) => values.reduce((text, value) => text.replace("%s", String(value)), texts[key]);
document.documentElement.lang = language;

// ---- the parts --------------------------------------------------------------------------------------------------------------

const percent = h("div.percent");
const distance = h("output");
const phase = h("div", null, h("span", null, t("phase_start")));
const lane = h("div.lane.k-plate", { role: "progressbar", "aria-label": t("loading"), "aria-valuemin": 0, "aria-valuemax": 100 });
const tip = h("p");

let done = 0;
/** @param {number} fraction 0 to 1; the game sometimes goes back a little, the number does not */
function progress(fraction) {
  done = Math.max(done, Math.min(fraction, 1));
  const now = Math.round(done * 100);
  percent.textContent = `${now} %`;
  distance.textContent = done === 1 ? t("here") : t("miles", new Intl.NumberFormat(language, { minimumFractionDigits: 1 }).format(Math.max(Math.ceil((1 - done) * CONFIG.miles * 10) / 10, 0.1)));
  lane.style.setProperty("--done", `${now}%`);
  lane.setAttribute("aria-valuenow", String(now));
  if (done === 1) enter("phase_character");
}

let current = "phase_start";
function enter(key) {
  if (key === current) return;
  current = key;
  phase.replaceChildren(h("span", null, t(key)));
}

let turn = Math.floor(Math.random() * texts.tips.length);
function nextTip() {
  turn = (turn + 1) % texts.tips.length;
  tip.replaceWith(tip); // starts its animation again
  tip.textContent = texts.tips[turn];
}

// ---- the music --------------------------------------------------------------------------------------------------------------

const KEY = "loading-screen";
const saved = JSON.parse(localStorage.getItem(KEY) ?? "null") ?? { volume: CONFIG.volume, paused: false };
const audio = new Audio();
let track = 0;

const title = h("strong");
const toggle = h("button.k-x", { type: "button", onclick: () => play(audio.paused) });

/** @param {boolean} on */
function play(on) {
  if (on) audio.play().catch(() => play(false)); // a browser wants a click first, the game does not
  else audio.pause();
  toggle.replaceChildren(icon(on ? "player-pause" : "player-play"));
  toggle.setAttribute("aria-label", t(on ? "pause" : "play"));
  keep({ paused: !on });
}

/** @param {number} index */
function choose(index) {
  track = index % CONFIG.tracks.length;
  audio.src = CONFIG.tracks[track].file;
  title.textContent = CONFIG.tracks[track].title;
}

/** @param {{ volume?: number, paused?: boolean }} change */
function keep(change) {
  Object.assign(saved, change);
  audio.volume = saved.volume;
  localStorage.setItem(KEY, JSON.stringify(saved));
}

function radio() {
  if (!CONFIG.tracks.length) return null;
  audio.loop = CONFIG.tracks.length === 1;
  audio.addEventListener("ended", () => (choose(track + 1), play(true)));
  choose(0);
  return h("section.radio.k-plate", { "aria-label": t("music") }, toggle,
    CONFIG.tracks.length > 1 && h("button.k-x", { type: "button", "aria-label": t("next"), onclick: () => (choose(track + 1), play(true)) }, icon("player-track-next")), title,
    h("label", null, h("input.k-range", { type: "range", min: 0, max: 1, step: 0.05, value: saved.volume, "aria-label": t("volume"), oninput: (e) => keep({ volume: Number(e.target.value) }) })));
}

// ---- the picture ------------------------------------------------------------------------------------------------------------

const FAR = 600; // metres
const NEAR = 15;
const LANES = [3.35, 7.05, 10.75];

/** One car: from the horizon to the camera, or away from it. Only transform and opacity move, so nothing is painted again. */
function drive(scene, coming, lane, seconds) {
  const frames = Array.from({ length: 25 }, (_, i) => {
    const size = NEAR / (FAR + (NEAR - FAR) * (i / 24) ** 0.5); // the closer, the more frames
    return { offset: (i / 24) ** 0.5, opacity: Math.min(1, size * 25 - 0.625), transform: `translate(calc(var(--w) * ${(coming ? -1 : 1) * lane * 3.82 * size}), calc(var(--w) * ${31.7 * size})) scale(${size})` };
  });
  const car = h(coming ? "div.car.coming" : "div.car.going");
  scene.append(car);
  car.animate(frames, { duration: seconds * 1000, delay: -Math.random() * seconds * 1000, iterations: Infinity, direction: coming ? "normal" : "reverse" });
}

function scenery() {
  const scene = document.querySelector(".scene");
  if (/\.(webm|mp4)$/.test(CONFIG.background)) scene.append(h("video", { src: CONFIG.background, autoplay: true, loop: true, muted: true }));
  else if (CONFIG.background) scene.style.backgroundImage = `url("${CONFIG.background}")`;
  else if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    for (const lane of LANES) for (const coming of [true, false]) for (const seconds of [11, 14, 17]) drive(scene, coming, lane, seconds + lane / 5);
  }
}

// ---- start ------------------------------------------------------------------------------------------------------------------

const lines = [
  guest.name && t("welcome", guest.name),
  guest.slots && t("online", guest.online, guest.slots),
  CONFIG.contact,
].filter(Boolean);
if (CONFIG.colour) document.documentElement.style.setProperty("--sign", CONFIG.colour);
document.getElementById("app").append(
  h("header.gantry", null,
    h("div.name", null, percent, h("h1", null, CONFIG.name), lines.map((line) => h("p", null, line))),
    h("div.board.k-plate", null, h("div", null, h("span", null, CONFIG.city), distance), phase)),
  h("aside.tip.k-plate", null, h("h2", null, t("tip")), tip),
  radio() ?? "",
  lane,
  h("div.curtain"),
);
scenery();
progress(0);
nextTip();
setInterval(nextTip, 9000);
if (CONFIG.tracks.length) play(!saved.paused);

/** What the game tells while it loads, by the name of the event. */
const PHASES = { INIT_BEFORE_MAP_LOADED: "phase_start", INIT_AFTER_MAP_LOADED: "phase_world", INIT_SESSION: "phase_session" };
const EVENTS = {
  loadProgress: ({ loadFraction }) => progress(loadFraction),
  startInitFunctionOrder: ({ type }) => PHASES[type] && enter(PHASES[type]),
  startDataFileEntries: () => enter("phase_files"),
  performMapLoadFunction: () => enter("phase_map"),
  /** From client.lua, 600 ms before the page is gone. */
  leave() {
    document.body.classList.add("leave");
    const fade = setInterval(() => (audio.volume > 0.02 ? (audio.volume -= 0.02) : clearInterval(fade)), 20);
  },
};
window.addEventListener("message", ({ data }) => {
  const heard = Object.hasOwn(EVENTS, data?.eventName) ? EVENTS[data.eventName] : null;
  if (typeof heard === "function") heard(data);
});

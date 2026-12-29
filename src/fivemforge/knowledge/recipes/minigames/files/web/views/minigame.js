// The frame around every minigame: title, how it goes, time left, and what the server gets at the end.
// A game is web/views/minigame/<name>.js and exports play(field, puzzle, api); see `Api` below for what it may use.
import { h, keys } from "../dom.js";
import { post, t } from "../nui.js";

/**
 * @typedef {object} Api
 * @property {AbortSignal} signal ends all listeners of the game: pass it to addEventListener
 * @property {(answer: any) => void} finish the player is done; the server checks the answer
 * @property {() => void} fail lost for certain, for example a broken pick
 * @property {(guess: any) => Promise<any>} guess asks the server while the game runs
 * @property {(step: (ms: number) => void) => void} frame calls step on every picture, with the ms since the game began
 * @property {(fn: (key: string) => void) => void} onKey ArrowLeft, ArrowUp, " ", Enter ... from keyboard and controller. A game that uses it
 *   gets the arrows itself; without it they move the focus from button to button
 * @property {Set<string>} held keys that are down now
 * @property {(...pairs: [string, string][]) => void} hint the keys of the game for the line at the bottom
 */

/** @type {Record<string, string>} */
const PAD = { left: "ArrowLeft", right: "ArrowRight", up: "ArrowUp", down: "ArrowDown", accept: "Enter" };

/** @param {HTMLElement} root @param {{ game: string, puzzle: any, seconds: number }} data */
export function open(root, { game, puzzle, seconds }) {
  const end = new AbortController();
  const time = h("i");
  const field = h(`div.game.${game}`, { tabindex: "0", data: { first: "" }, "aria-label": t(`game_${game}_how`) });
  const result = h("p.verdict", { role: "status" });
  const hints = h("div", null, keys(["Esc", t("game_quit")]));
  const windowElement = h("main.window.minigame", { role: "dialog", "aria-label": t(`game_${game}`) },
    h("header.sign", null, h("h1", null, t(`game_${game}`))),
    h("div.body", null, h("p.hint", null, t(`game_${game}_how`)), field, h("div.bar", null, time)),
    h("footer.foot", null, hints, result));
  root.append(h("div.stage", null, windowElement));

  const began = performance.now();
  let over = false;
  let closing = 0;

  /** @param {any} answer @param {boolean} good */
  function done(answer, good) {
    if (over) return;
    over = true;
    end.abort();
    windowElement.classList.add(good ? "won" : "lost");
    result.textContent = t(good ? "game_won" : "game_lost");
    post("gameDone", { answer });
    closing = window.setTimeout(() => post("close"), 900);
  }

  /** @type {((key: string) => void)[]} */
  const heard = [];
  /** @type {Set<string>} */
  const held = new Set();
  const { signal } = end;
  /** @param {string} key */
  const tell = (key) => heard.forEach((fn) => fn(key));
  windowElement.addEventListener("keydown", (event) => {
    held.add(event.key);
    if (!heard.length || event.key === "Escape" || event.key === "Tab") return;
    event.preventDefault();
    event.stopPropagation();
    if (!event.repeat) tell(event.key);
  }, { signal });
  windowElement.addEventListener("keyup", (event) => held.delete(event.key), { signal });
  windowElement.addEventListener("pad", (event) => {
    if (!heard.length) return;
    event.preventDefault();
    tell(PAD[/** @type {CustomEvent} */ (event).detail]);
  }, { signal });
  field.addEventListener("click", (event) => event.target === field && !event.detail && tell("Enter"), { signal }); // the controller clicks what has the focus
  field.addEventListener("pointerdown", (event) => event.preventDefault(), { signal }); // the focus stays on the game

  /** @param {(ms: number) => void} step */
  function frame(step) {
    requestAnimationFrame(function next() {
      if (over) return;
      step(performance.now() - began);
      requestAnimationFrame(next);
    });
  }
  frame((ms) => {
    const left = 1 - ms / (seconds * 1000);
    time.style.transform = `scaleX(${Math.max(0, left)})`;
    if (left <= 0) done(null, false);
  });

  import(`./minigame/${game}.js`).then((file) => {
    if (over) return;
    file.play(field, puzzle, {
      signal: end.signal,
      finish: (/** @type {any} */ answer) => done(answer, true),
      fail: () => done(null, false),
      guess: (/** @type {any} */ guess) => post("gameGuess", guess),
      onKey: (/** @type {(key: string) => void} */ fn) => heard.push(fn),
      held,
      hint: (/** @type {[string, string][]} */ ...pairs) => hints.replaceChildren(keys(...pairs, ["Esc", t("game_quit")])),
      frame,
    });
    if (!field.contains(document.activeElement)) field.focus();
  });
  return {
    close() {
      over = true;
      clearTimeout(closing);
      end.abort();
    },
  };
}

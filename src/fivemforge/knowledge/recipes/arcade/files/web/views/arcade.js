// The frame around a game on a canvas: score, keys, and at the end the list of the best.
// A game is web/views/arcade/<name>.js and exports play(ctx, api); see `Api` below for what it may use.
import { h, keys } from "../dom.js";
import { gameKeys } from "../gamekeys.js";
import { number, post, t } from "../nui.js";

const WIDTH = 480;
const HEIGHT = 400;
const STEP = 1000 / 60; // the game goes on in equal steps, however many pictures the PC makes

/**
 * @typedef {object} Api
 * @property {number} width
 * @property {number} height
 * @property {(step: (ms: number) => void, draw: () => void) => void} loop
 * @property {(fn: (key: string) => void) => void} onKey
 * @property {Set<string>} held keys that are down now
 * @property {(name: string) => string} colour a colour of the page, "amber" for --amber
 * @property {(points: number) => void} score all points so far
 * @property {() => void} over the game is lost
 */

/** @param {HTMLElement} root @param {{ id: number, game: string }} data */
export function open(root, data) {
  let { id } = data;
  const { game } = data;
  /** @type {AbortController | null} */
  let round = null;
  const points = h("span.plate", null, "0");
  const canvas = /** @type {HTMLCanvasElement} */ (h("canvas", { width: WIDTH, height: HEIGHT, tabindex: "0", "aria-label": t(`arcade_${game}_how`), data: { first: "" } }));
  const end = h("div.end", { hidden: true });
  const windowElement = h("main.window.arcade", { role: "dialog", "aria-label": t(`arcade_${game}`) },
    h("header.sign.head", null, h("h1", null, t(`arcade_${game}`)), points),
    h("div.field", null, canvas, end),
    h("footer.foot", null, keys(...KEYS[game], ["Esc", t("arcade_quit")])));
  root.append(h("div.stage", null, windowElement));
  const context = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  const style = getComputedStyle(document.documentElement);

  async function begin() {
    const mine = (round = new AbortController());
    let score = 0;
    end.hidden = true;
    points.textContent = "0";
    context.clearRect(0, 0, WIDTH, HEIGHT);
    canvas.focus();
    const { play } = await import(`./arcade/${game}.js`);
    if (mine.signal.aborted) return;
    play(context, {
      width: WIDTH,
      height: HEIGHT,
      ...gameKeys(windowElement, mine.signal),
      colour: (/** @type {string} */ name) => style.getPropertyValue(`--${name}`).trim(),
      score: (/** @type {number} */ now) => ((score = now), (points.textContent = number(now))),
      over: () => finish(mine, score),
      loop(/** @type {(ms: number) => void} */ step, /** @type {() => void} */ draw) {
        let last = performance.now();
        let rest = 0;
        requestAnimationFrame(function next() {
          if (mine.signal.aborted) return;
          const now = performance.now();
          rest = Math.min(rest + now - last, 250); // after a pause it goes on where it stopped
          last = now;
          for (; rest >= STEP && !mine.signal.aborted; rest -= STEP) step(STEP);
          draw();
          requestAnimationFrame(next);
        });
      },
    });
  }

  /** @param {AbortController} mine @param {number} score */
  async function finish(mine, score) {
    if (mine.signal.aborted) return;
    mine.abort();
    const result = await post("arcadeDone", { id, score });
    if (round !== mine) return;
    const again = h("button.btn.go", { type: "button", onclick: async () => {
      const next = await post("arcadeAgain");
      if (!next) return;
      id = next;
      begin();
    } }, t("arcade_again"));
    end.replaceChildren(
      h("h2", { role: "status" }, t(result?.place ? "arcade_place" : "arcade_over", result?.place)),
      h("ol", null, (result?.best ?? []).map((/** @type {{ name: string, score: number }} */ row, /** @type {number} */ i) =>
        h("li", { "aria-current": i + 1 === result.place ? "true" : null }, h("span", null, row.name), h("span", null, number(row.score))))),
      again);
    end.hidden = false;
    again.focus();
  }

  begin();
  return {
    close() {
      round?.abort();
      round = null;
    },
  };
}

/** @type {Record<string, [string, string][]>} */
const KEYS = {
  get snake() { return [["← ↑ ↓ →", t("arcade_steer")]]; },
  get blocks() { return [["← →", t("arcade_move")], ["↑", t("arcade_turn")], ["↓", t("arcade_down")], ["Space", t("arcade_drop")]]; },
  get lanes() { return [["← →", t("arcade_lane")]]; },
};

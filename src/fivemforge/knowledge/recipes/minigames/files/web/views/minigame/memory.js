import { h } from "../../dom.js";

/** @param {number} ms */
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

/** @param {HTMLElement} field @param {{ order: number[], ms: number }} puzzle @param {import("../minigame.js").Api} api */
export async function play(field, puzzle, api) {
  /** @type {number[]} */
  const answer = [];
  const tiles = Array.from({ length: 9 }, (_, i) => h("button", { type: "button", disabled: true, "aria-label": String(i + 1), onclick: () => press(i) }));
  field.append(...tiles);

  await wait(500);
  for (const tile of puzzle.order) {
    if (api.signal.aborted) return;
    tiles[tile - 1].classList.add("lit");
    await wait(puzzle.ms * 0.7);
    tiles[tile - 1].classList.remove("lit");
    await wait(puzzle.ms * 0.3);
  }
  tiles.forEach((tile) => (tile.disabled = false));
  tiles[4].focus();

  /** @param {number} i */
  function press(i) {
    if (puzzle.order[answer.length] !== i + 1) return api.fail();
    answer.push(i + 1);
    tiles[i].classList.add("right");
    setTimeout(() => tiles[i].classList.remove("right"), 160);
    if (answer.length === puzzle.order.length) api.finish(answer);
  }
}

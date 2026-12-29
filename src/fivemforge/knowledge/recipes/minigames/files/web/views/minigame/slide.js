import { h } from "../../dom.js";
import { t } from "../../nui.js";

const STEP = { ArrowUp: 3, ArrowDown: -3, ArrowLeft: 1, ArrowRight: -1 };

/** @param {HTMLElement} field @param {{ board: number[] }} puzzle @param {import("../minigame.js").Api} api */
export function play(field, puzzle, api) {
  const board = [...puzzle.board];
  /** @type {number[]} */
  const moves = [];
  const cells = board.map((_, i) => h("button", { type: "button", tabindex: "-1", onclick: () => move(i) }));
  field.append(...cells);

  function draw() {
    cells.forEach((cell, i) => {
      cell.textContent = board[i] === 9 ? "" : String(board[i]);
      cell.classList.toggle("gap", board[i] === 9);
    });
  }

  /** @param {number} cell */
  function move(cell) {
    const gap = board.indexOf(9);
    const beside = Math.abs(Math.floor(gap / 3) - Math.floor(cell / 3)) + Math.abs((gap % 3) - (cell % 3)) === 1;
    if (!beside) return;
    [board[gap], board[cell]] = [board[cell], 9];
    moves.push(cell + 1);
    draw();
    if (board.every((tile, i) => tile === i + 1)) api.finish(moves);
  }

  api.onKey((key) => {
    const step = STEP[/** @type {keyof typeof STEP} */ (key)];
    const cell = board.indexOf(9) + (step ?? 0);
    if (step && cell >= 0 && cell < 9) move(cell);
  });
  api.hint(["← ↑ ↓ →", t("game_move")]);
  draw();
}

const CELL = 20;
const COLUMNS = 10;
const ROWS = 20;
const POINTS = [0, 10, 30, 60, 100]; // for so many full rows at once

const SHAPES = [
  ["....", "####", "....", "...."],
  ["##", "##"],
  [".#.", "###", "..."],
  [".##", "##.", "..."],
  ["##.", ".##", "..."],
  ["#..", "###", "..."],
  ["..#", "###", "..."],
].map((rows) => rows.map((row) => [...row].map((c) => c === "#")));
const COLOURS = ["#6cc7f0", "#ffb81c", "#c79bf2", "#6fdba8", "#ff9b92", "#7ea6ff", "#ff9f5a"];

/** @typedef {{ kind: number, cells: boolean[][], x: number, y: number }} Piece */

/** @param {CanvasRenderingContext2D} ctx @param {import("../arcade.js").Api} api */
export function play(ctx, { width, height, loop, onKey, held, colour, score, over }) {
  const left = (width - COLUMNS * CELL) / 2;
  /** @type {(number | null)[][]} */
  const board = Array.from({ length: ROWS }, () => Array(COLUMNS).fill(null));
  /** @type {number[]} */
  let bag = [];
  let points = 0;
  let lines = 0;
  let fallen = 0;
  let pushed = 0;
  let next = draw();
  let piece = spawn();

  /** Every kind comes once before any comes again. @returns {number} */
  function draw() {
    if (!bag.length) {
      bag = SHAPES.map((_, i) => i);
      for (let i = bag.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [bag[i], bag[j]] = [bag[j], bag[i]];
      }
    }
    return /** @type {number} */ (bag.pop());
  }

  /** @returns {Piece} */
  function spawn() {
    const kind = next;
    next = draw();
    const cells = SHAPES[kind];
    return { kind, cells, x: Math.floor((COLUMNS - cells.length) / 2), y: kind === 0 ? -1 : 0 };
  }

  /** @param {boolean[][]} cells @param {number} x @param {number} y */
  const fits = (cells, x, y) => cells.every((row, dy) => row.every((full, dx) =>
    !full || (x + dx >= 0 && x + dx < COLUMNS && y + dy < ROWS && (y + dy < 0 || board[y + dy][x + dx] === null))));

  /** @param {number} step */
  function move(step) {
    if (fits(piece.cells, piece.x + step, piece.y)) piece.x += step;
  }

  function turn() {
    const cells = piece.cells[0].map((_, x) => piece.cells.map((row) => row[x]).reverse());
    const step = [0, -1, 1, -2, 2].find((dx) => fits(cells, piece.x + dx, piece.y)); // away from a wall or a neighbour
    if (step === undefined) return;
    piece.cells = cells;
    piece.x += step;
  }

  function land() {
    let outside = false;
    piece.cells.forEach((row, dy) => row.forEach((full, dx) => {
      if (!full) return;
      if (piece.y + dy < 0) outside = true;
      else board[piece.y + dy][piece.x + dx] = piece.kind;
    }));
    const kept = board.filter((row) => row.includes(null));
    const full = ROWS - kept.length;
    if (full) {
      board.splice(0, ROWS, ...Array.from({ length: full }, () => Array(COLUMNS).fill(null)), ...kept);
      lines += full;
      score((points += POINTS[full]));
    }
    piece = spawn();
    if (outside || !fits(piece.cells, piece.x, piece.y)) over();
  }

  function down() {
    fallen = 0;
    if (fits(piece.cells, piece.x, piece.y + 1)) piece.y++;
    else land();
  }

  onKey((key) => {
    if (key === "ArrowLeft" || key === "a") (pushed = -170), move(-1);
    if (key === "ArrowRight" || key === "d") (pushed = -170), move(1);
    if (key === "ArrowUp" || key === "w" || key === "Enter") turn();
    if (key === "ArrowDown" || key === "s") down();
    if (key === " ") {
      while (fits(piece.cells, piece.x, piece.y + 1)) piece.y++;
      land();
    }
  });

  loop((ms) => {
    const side = Number(held.has("ArrowRight") || held.has("d")) - Number(held.has("ArrowLeft") || held.has("a"));
    pushed += ms;
    if (side && pushed >= 45) {
      pushed = 0;
      move(side);
    }
    fallen += ms;
    if (fallen >= (held.has("ArrowDown") || held.has("s") ? 45 : Math.max(90, 700 - lines * 12))) down();
  }, () => {
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = colour("road");
    ctx.fillRect(left, 0, COLUMNS * CELL, height);
    /** @param {number} x @param {number} y @param {number} kind @param {number} [alpha] */
    const cell = (x, y, kind, alpha = 1) => {
      ctx.globalAlpha = alpha;
      ctx.fillStyle = COLOURS[kind];
      ctx.fillRect(left + x * CELL + 1, y * CELL + 1, CELL - 2, CELL - 2);
      ctx.globalAlpha = 1;
    };
    board.forEach((row, y) => row.forEach((kind, x) => kind !== null && cell(x, y, kind)));
    let ground = piece.y;
    while (fits(piece.cells, piece.x, ground + 1)) ground++;
    piece.cells.forEach((row, dy) => row.forEach((full, dx) => {
      if (!full) return;
      cell(piece.x + dx, ground + dy, piece.kind, 0.25); // where it will land
      cell(piece.x + dx, piece.y + dy, piece.kind);
    }));
    SHAPES[next].forEach((row, dy) => row.forEach((full, dx) => full && cell(COLUMNS + 1.5 + dx, 1 + dy, next)));
  });
}

// Blocks: a well nine wide. Full rows go away, more at once count far more. Up turns, down hurries, swipe down or b drops.
const CELL = 40;
const COLS = 9;
const ROWS = 15;
const POINTS = [0, 40, 120, 300, 600];
// Our own set: pieces of three, four and five. The first cell is the one they turn around.
const PIECES = [
  { colour: "#ff6b5e", cells: [[0, 0], [-1, 0], [1, 0]] },
  { colour: "#ffb52e", cells: [[0, 0], [1, 0], [0, 1]] },
  { colour: "#f9e14b", cells: [[0, 0], [1, 0], [0, 1], [1, 1]], still: true },
  { colour: "#58d68d", cells: [[0, 0], [-1, 0], [1, 0], [0, -1]] },
  { colour: "#3fc1ff", cells: [[0, 0], [-1, 0], [1, 0], [1, -1]] },
  { colour: "#7a86ff", cells: [[0, 0], [-1, 0], [1, 0], [-1, -1]] },
  { colour: "#d77bff", cells: [[0, 0], [-1, 0], [0, -1], [1, -1]] },
  { colour: "#ff7bbd", cells: [[0, 0], [-1, 0], [1, 0], [0, -1], [0, 1]], still: true },
];

let well; // rows of colours or null
let piece; // { colour, cells, still, x, y }
let next;
let fall; // seconds to the next step down
let slide; // seconds to the next step sideways while the key is held
let rest; // seconds the piece already lies
let rows;
let flash; // { rows, left } while full rows light up
let plan; // of the demo player

const level = () => Math.floor(rows / 8);
const pace = () => Math.max(0.09, 0.75 * 0.83 ** level());
const fits = (cells, x, y) => cells.every(([cx, cy]) => x + cx >= 0 && x + cx < COLS && y + cy < ROWS && (y + cy < 0 || !well[y + cy][x + cx]));
const turned = (cells) => cells.map(([x, y]) => [-y, x]);

function bring(api) {
  piece = { ...next, x: 4, y: 0 };
  next = api.pick(PIECES);
  fall = pace();
  rest = 0;
  plan = null;
  if (!fits(piece.cells, piece.x, piece.y)) {
    api.sfx(200, 50, 0.6, "sawtooth", 0.05);
    api.shake(8);
    api.over();
  }
}

function reset(api) {
  well = Array.from({ length: ROWS }, () => Array(COLS).fill(null));
  rows = slide = 0;
  flash = null;
  next = PIECES[api.roll(7)];
  bring(api);
}

function land(api) {
  for (const [x, y] of piece.cells) if (piece.y + y >= 0) well[piece.y + y][piece.x + x] = piece.colour;
  const full = well.flatMap((row, i) => (row.every(Boolean) ? [i] : []));
  api.sfx(150, 90, 0.07, "square", 0.05);
  if (!full.length) return bring(api);
  flash = { rows: full, left: 0.22 };
  rows += full.length;
  const points = POINTS[Math.min(full.length, 4)] * (level() + 1);
  api.score += points;
  api.float(180, full[0] * CELL, `+${points}`, "#ffffff", 26);
  api.shake(full.length * 2);
  full.forEach((_, i) => api.sfx(420 + i * 140, 620 + i * 160, 0.12, "triangle", 0.07, i * 0.06));
}

function step(x, y) {
  if (!fits(piece.cells, piece.x + x, piece.y + y)) return false;
  piece.x += x;
  piece.y += y;
  return true;
}

function update(dt, input, api) {
  if (flash) {
    if ((flash.left -= dt) > 0) return;
    for (const row of flash.rows) {
      well[row].forEach((colour, x) => api.burst(x * CELL + 20, row * CELL + 20, colour, 2));
      well.splice(row, 1);
      well.unshift(Array(COLS).fill(null));
    }
    flash = null;
    return bring(api);
  }
  if ((input.pressed.has("up") || input.pressed.has("a") && !input.point || input.tap) && !piece.still) {
    const cells = turned(piece.cells);
    const side = [0, -1, 1, -2, 2].find((x) => fits(cells, piece.x + x, piece.y)); // a wall pushes the piece aside
    if (side !== undefined) {
      piece = { ...piece, cells, x: piece.x + side };
      rest = 0;
      api.sfx(480, 560, 0.05, "triangle", 0.05);
    }
  }
  const pressed = Number(input.pressed.has("right")) - Number(input.pressed.has("left"));
  slide -= dt;
  if (pressed || (input.x && slide <= 0)) {
    if (step(pressed || input.x, 0)) api.sfx(300, 300, 0.025, "square", 0.03);
    slide = pressed ? 0.18 : 0.05;
  }
  if (input.pressed.has("b") || (input.pressed.has("down") && !input.y)) { // a swipe down has no key that is held
    let deep = 0;
    while (step(0, 1)) deep++;
    api.score += deep;
    api.shake(4);
    return land(api);
  }
  fall -= dt * (input.y > 0 ? Math.max(1, pace() / 0.045) : 1);
  if (fall > 0) return;
  fall += pace();
  if (step(0, 1)) rest = 0;
  else if ((rest += pace()) >= 0.4) land(api);
}

function cell(g, x, y, colour, size = CELL) {
  g.fillStyle = colour;
  g.beginPath(); g.roundRect(x + 1, y + 1, size - 2, size - 2, size * 0.16); g.fill();
  g.fillStyle = "rgb(255 255 255 / 0.32)";
  g.beginPath(); g.roundRect(x + size * 0.12, y + size * 0.1, size * 0.76, size * 0.18, size * 0.08); g.fill();
  g.fillStyle = "rgb(0 0 0 / 0.2)";
  g.beginPath(); g.roundRect(x + 1, y + size * 0.78, size - 2, size * 0.22 - 1, size * 0.1); g.fill();
}

function draw(g, api) {
  g.fillStyle = "#181433";
  g.fillRect(-10, -10, api.W + 20, api.H + 20);
  g.fillStyle = "#211c45";
  for (let x = 0; x < COLS; x += 2) g.fillRect(x * CELL, 0, CELL, api.H);
  well.forEach((row, y) => row.forEach((colour, x) => {
    if (colour) cell(g, x * CELL, y * CELL, flash?.rows.includes(y) ? "#ffffff" : colour);
  }));
  if (!flash) {
    let deep = piece.y;
    while (fits(piece.cells, piece.x, deep + 1)) deep++;
    g.strokeStyle = piece.colour;
    g.lineWidth = 2;
    g.globalAlpha = 0.55;
    for (const [x, y] of piece.cells) {
      g.beginPath(); g.roundRect((piece.x + x) * CELL + 3, (deep + y) * CELL + 3, CELL - 6, CELL - 6, 5); g.stroke();
    }
    g.globalAlpha = 1;
    for (const [x, y] of piece.cells) cell(g, (piece.x + x) * CELL, (piece.y + y) * CELL, piece.colour);
  }
  g.globalAlpha = 0.85;
  g.fillStyle = "#0e0b22";
  g.beginPath(); g.roundRect(286, 8, 66, 58, 8); g.fill();
  g.globalAlpha = 1;
  for (const [x, y] of next.cells) cell(g, 311 + x * 15, 32 + y * 15, next.colour, 15);
}

/** Tries every place for the piece and takes the flattest one without holes. */
function demo(input, tick) {
  if (flash || tick % 5) return;
  if (!plan) {
    let cells = piece.cells;
    let best = -Infinity;
    for (let turn = 0; turn < (piece.still ? 1 : 4); turn++) {
      for (let x = 0; x < COLS; x++) {
        if (!fits(cells, x, 0)) continue;
        let y = 0;
        while (fits(cells, x, y + 1)) y++;
        const filled = (cx, cy) => well[cy]?.[cx] || cells.some(([a, b]) => x + a === cx && y + b === cy);
        let value = 0;
        let before = null;
        for (let cx = 0; cx < COLS; cx++) {
          let top = 0;
          while (top < ROWS && !filled(cx, top)) top++;
          for (let cy = top; cy < ROWS; cy++) if (!filled(cx, cy)) value -= 8;
          value -= (ROWS - top) * 0.5 + (before === null ? 0 : Math.abs(before - top) * 0.9);
          before = top;
        }
        for (let cy = 0; cy < ROWS; cy++) if (well[cy].every((_, cx) => filled(cx, cy))) value += 9;
        if (value > best) [best, plan] = [value, { x, turn }];
      }
      cells = turned(cells);
    }
    plan ??= { x: piece.x, turn: 0 };
  }
  if (plan.turn > 0) {
    plan.turn--;
    input.pressed.add("up");
  } else if (piece.x !== plan.x && !plan.stuck) {
    const from = piece.x;
    input.pressed.add(piece.x < plan.x ? "right" : "left");
    if (plan.from === from) plan.stuck = true;
    plan.from = from;
  } else input.pressed.add("b");
}

export default { reset, update, draw, demo };

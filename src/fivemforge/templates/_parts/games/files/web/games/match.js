// Match three: swap two neighbours so that three or more alike stand in a line. Sixty seconds; big matches give time back.
const SIZE = 48;
const N = 7;
const LEFT = 12;
const TOP = 152;
const KINDS = 6;
const WAYS = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };
const COLOURS = ["#ff5c6c", "#ffb52e", "#5ad07a", "#3fb6ff", "#b17bff", "#f3f0e6"];

let field; // field[y][x] = { kind, dy, gone } ; dy: pixels it still has to fall
let cursor;
let picked; // a cell that is held, or null
let swap; // { a, b, back, t } two gems on their way
let clearing; // seconds until the matched gems are gone
let time;
let chain;

const at = (x, y) => field[y]?.[x];
const inside = (x, y) => x >= 0 && y >= 0 && x < N && y < N;

/** Cells in lines of three or more. */
function matches() {
  const found = new Set();
  let longest = 0;
  for (const [dx, dy] of [[1, 0], [0, 1]]) for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
    if (at(x - dx, y - dy)?.kind === at(x, y).kind) continue;
    let run = 1;
    while (at(x + dx * run, y + dy * run)?.kind === at(x, y).kind) run++;
    if (run < 3) continue;
    longest = Math.max(longest, run);
    for (let i = 0; i < run; i++) found.add(at(x + dx * i, y + dy * i));
  }
  return { found, longest };
}

function change(a, b) {
  [field[a.y][a.x], field[b.y][b.x]] = [field[b.y][b.x], field[a.y][a.x]];
}

/** A swap that makes a line, or null. */
function hint() {
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) for (const [dx, dy] of [[1, 0], [0, 1]]) {
    const [a, b] = [{ x, y }, { x: x + dx, y: y + dy }];
    if (!inside(b.x, b.y)) continue;
    change(a, b);
    const good = matches().found.size > 0;
    change(a, b);
    if (good) return { a, b };
  }
  return null;
}

function fill(api) {
  do {
    field = Array.from({ length: N }, () => Array.from({ length: N }, () => ({ kind: api.roll(KINDS), dy: 0 })));
  } while (matches().found.size || !hint());
}

function reset(api) {
  fill(api);
  cursor = { x: 3, y: 3 };
  picked = swap = null;
  clearing = chain = 0;
  time = 60;
}

function begin(a, b, api) {
  if (!inside(b.x, b.y)) return;
  change(a, b);
  swap = { a, b, t: 0, back: matches().found.size === 0 };
  picked = null;
  cursor = { ...b };
  api.sfx(380, 520, 0.07, "triangle", 0.05);
}

function clear(api) {
  const { found, longest } = matches();
  if (!found.size) {
    chain = 0;
    if (!hint()) fill(api); // nothing left to do: a new field
    return;
  }
  chain++;
  const points = found.size * 10 * chain;
  api.score += points;
  time = Math.min(60, time + (longest > 3 ? 3 : 0) + (chain > 1 ? 1 : 0));
  let sum = [0, 0];
  field.forEach((row, y) => row.forEach((gem, x) => {
    if (!found.has(gem)) return;
    gem.gone = true;
    sum = [sum[0] + x, sum[1] + y];
    api.burst(LEFT + x * SIZE + 24, TOP + y * SIZE + 24, COLOURS[gem.kind], 5, 130);
  }));
  api.float(LEFT + (sum[0] / found.size) * SIZE + 24, TOP + (sum[1] / found.size) * SIZE + 20, chain > 1 ? `${points} x${chain}` : `+${points}`, "#ffffff", 22);
  api.sfx(440 * 1.12 ** chain, 880 * 1.12 ** chain, 0.16, "triangle", 0.08);
  clearing = 0.16;
}

function drop(api) {
  for (let x = 0; x < N; x++) {
    const kept = field.map((row) => row[x]).filter((gem) => !gem.gone);
    const missing = N - kept.length;
    const fresh = Array.from({ length: missing }, () => ({ kind: api.roll(KINDS), dy: missing * SIZE }));
    let y = N;
    for (const gem of [...kept].reverse()) {
      y--;
      gem.dy += (y - field.findIndex((row) => row[x] === gem)) * SIZE;
    }
    [...fresh, ...kept].forEach((gem, i) => { gem.column = i; });
    [...fresh, ...kept].forEach((gem, i) => { field[i][x] = gem; });
  }
}

function update(dt, input, api) {
  time -= dt;
  if (time <= 0 && !clearing && !swap) {
    api.sfx(520, 130, 0.5, "triangle", 0.08);
    return api.over();
  }
  if (swap) {
    swap.t += dt / 0.14;
    if (swap.t < 1) return;
    if (swap.back) {
      change(swap.a, swap.b);
      swap = { a: swap.a, b: swap.b, t: 0, back: false, over: true };
      api.sfx(200, 150, 0.09, "square", 0.03);
      return;
    }
    const over = swap.over;
    swap = null;
    if (!over) clear(api);
    return;
  }
  if (clearing > 0) {
    clearing -= dt;
    if (clearing <= 0) drop(api);
    return;
  }
  let falling = false;
  for (const gem of field.flat()) if (gem.dy > 0) {
    gem.v = (gem.v ?? 0) + 2600 * dt;
    gem.dy = Math.max(0, gem.dy - gem.v * dt);
    if (gem.dy === 0) gem.v = 0;
    falling = true;
  }
  if (falling) {
    if (field.flat().every((gem) => gem.dy === 0)) clear(api);
    return;
  }

  const cell = (p) => ({ x: Math.floor((p.x - LEFT) / SIZE), y: Math.floor((p.y - TOP) / SIZE) });
  if (input.point && input.pressed.has("a")) {
    const c = cell(input.point);
    if (inside(c.x, c.y)) {
      if (picked && Math.abs(picked.x - c.x) + Math.abs(picked.y - c.y) === 1) return begin(picked, c, api);
      cursor = c;
      picked = c;
    }
    return;
  }
  if (input.point && picked) { // pulled to a neighbour
    const dx = input.point.x - (LEFT + picked.x * SIZE + 24);
    const dy = input.point.y - (TOP + picked.y * SIZE + 24);
    if (Math.max(Math.abs(dx), Math.abs(dy)) > 30) {
      const way = Math.abs(dx) > Math.abs(dy) ? [Math.sign(dx), 0] : [0, Math.sign(dy)];
      begin(picked, { x: picked.x + way[0], y: picked.y + way[1] }, api);
    }
    return;
  }
  if (input.pressed.has("a")) {
    picked = picked ? null : { ...cursor };
    api.sfx(660, 700, 0.03, "sine", 0.04);
  }
  for (const key of input.pressed) {
    if (!WAYS[key]) continue;
    const to = { x: cursor.x + WAYS[key][0], y: cursor.y + WAYS[key][1] };
    if (picked) return begin(picked, to, api);
    if (inside(to.x, to.y)) cursor = to;
  }
}

/** Every kind has a shape of its own, so that nobody needs to tell the colours apart. */
const SHAPES = [
  (g) => { g.moveTo(0, -17); g.lineTo(17, 0); g.lineTo(0, 17); g.lineTo(-17, 0); },
  (g) => g.arc(0, 0, 15.5, 0, 7),
  (g) => g.roundRect(-14, -14, 28, 28, 5),
  (g) => { g.moveTo(0, -17); g.lineTo(17, 13); g.lineTo(-17, 13); },
  (g) => { for (let i = 0; i < 6; i++) g.lineTo(Math.cos((i * Math.PI) / 3) * 17, Math.sin((i * Math.PI) / 3) * 17); },
  (g) => { for (let i = 0; i < 10; i++) { const r = i % 2 ? 8.5 : 18; g.lineTo(Math.sin((i * Math.PI) / 5) * r, -Math.cos((i * Math.PI) / 5) * r); } },
];

function draw(g, api) {
  const back = g.createLinearGradient(0, 0, 0, api.H);
  back.addColorStop(0, "#23344f");
  back.addColorStop(1, "#101a2b");
  g.fillStyle = back;
  g.fillRect(-10, -10, api.W + 20, api.H + 20);

  g.fillStyle = "#0b1322";
  g.beginPath(); g.roundRect(LEFT, 92, 336, 20, 10); g.fill();
  g.fillStyle = time < 10 ? "#ff5c6c" : "#5ad07a";
  g.beginPath(); g.roundRect(LEFT + 3, 95, Math.max(14, (330 * Math.max(0, time)) / 60), 14, 7); g.fill();
  api.text(g, Math.max(0, Math.ceil(time)), 180, 60, 38, { align: "center", colour: time < 10 ? "#ff8b96" : "#ffffff" });

  g.fillStyle = "#0b1322";
  g.beginPath(); g.roundRect(LEFT - 6, TOP - 6, N * SIZE + 12, N * SIZE + 12, 14); g.fill();
  g.save();
  g.beginPath(); g.rect(LEFT, TOP, N * SIZE, N * SIZE); g.clip();
  for (let y = 0; y < N; y++) for (let x = 0; x < N; x++) {
    g.fillStyle = (x + y) % 2 ? "#16223a" : "#1a2843";
    g.fillRect(LEFT + x * SIZE, TOP + y * SIZE, SIZE, SIZE);
  }
  field.forEach((row, y) => row.forEach((gem, x) => {
    let px = LEFT + x * SIZE + 24;
    let py = TOP + y * SIZE + 24 - gem.dy;
    if (swap) {
      const mine = swap.a.x === x && swap.a.y === y ? swap.b : swap.b.x === x && swap.b.y === y ? swap.a : null;
      if (mine) {
        px += (mine.x - x) * SIZE * (1 - swap.t);
        py += (mine.y - y) * SIZE * (1 - swap.t);
      }
    }
    const big = gem.gone ? Math.max(0, clearing / 0.16) : picked && picked.x === x && picked.y === y ? 1.12 + Math.sin(api.time * 9) * 0.05 : 1;
    g.save();
    g.translate(px, py);
    g.scale(big, big);
    g.fillStyle = "rgb(0 0 0 / 0.35)";
    g.beginPath(); g.save(); g.translate(0, 3); SHAPES[gem.kind](g); g.restore(); g.fill();
    g.fillStyle = COLOURS[gem.kind];
    g.beginPath(); SHAPES[gem.kind](g); g.closePath(); g.fill();
    g.strokeStyle = "rgb(255 255 255 / 0.5)";
    g.lineWidth = 2;
    g.save(); g.scale(0.66, 0.66); g.beginPath(); SHAPES[gem.kind](g); g.closePath(); g.stroke(); g.restore();
    g.restore();
  }));
  g.restore();
  if (!swap) {
    g.strokeStyle = picked ? "#ffffff" : "rgb(255 255 255 / 0.6)";
    g.lineWidth = 3;
    g.beginPath(); g.roundRect(LEFT + cursor.x * SIZE + 2, TOP + cursor.y * SIZE + 2, SIZE - 4, SIZE - 4, 9); g.stroke();
  }
}

function demo(input, step) {
  if (step % 24 || swap || clearing > 0 || field.flat().some((gem) => gem.dy)) return;
  const best = hint();
  if (!best) return;
  if (picked) return void input.pressed.add(best.b.x > best.a.x ? "right" : "down");
  cursor = { ...best.a };
  input.pressed.add("a");
}

export default { reset, update, draw, demo };

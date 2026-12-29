// Snake: eat, grow, do not bite yourself. Golden fruit is worth five and does not wait.
const CELL = 20;
const COLS = 18;
const ROWS = 30;
const WAYS = { left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1] };

let body; // cells, the head first
let way;
let turns; // up to two turns ahead, so that quick fingers lose none
let wait; // seconds to the next move
let grow;
let fruit;
let gold; // { x, y, left } or null
let eaten;

const pace = () => Math.max(0.07, 0.15 - eaten * 0.0022);
const taken = (x, y) => body.some((c) => c.x === x && c.y === y);
const outside = (x, y) => x < 0 || y < 0 || x >= COLS || y >= ROWS;

function free(api) {
  for (;;) {
    const x = api.roll(COLS);
    const y = api.roll(ROWS);
    if (!taken(x, y) && !(fruit && fruit.x === x && fruit.y === y)) return { x, y };
  }
}

function reset(api) {
  body = [{ x: 8, y: 16 }, { x: 8, y: 17 }, { x: 8, y: 18 }, { x: 8, y: 19 }];
  way = "up";
  turns = [];
  wait = 0.15;
  grow = eaten = 0;
  fruit = gold = null;
  fruit = free(api);
}

function update(dt, input, api) {
  for (const key of input.pressed) {
    const before = turns[turns.length - 1] ?? way;
    if (WAYS[key] && turns.length < 2 && Math.abs(WAYS[key][0]) !== Math.abs(WAYS[before][0])) turns.push(key);
  }
  if (gold && (gold.left -= dt) <= 0) gold = null;
  if ((wait -= dt) > 0) return;
  wait += pace();
  way = turns.shift() ?? way;

  const head = { x: body[0].x + WAYS[way][0], y: body[0].y + WAYS[way][1] };
  if (outside(head.x, head.y) || taken(head.x, head.y)) {
    api.sfx(220, 60, 0.4, "sawtooth", 0.05);
    api.shake(10);
    return api.over();
  }
  body.unshift(head);
  const red = head.x === fruit.x && head.y === fruit.y;
  const golden = !red && gold && head.x === gold.x && head.y === gold.y;
  if (red || golden) {
    const [points, colour] = red ? [10, "#ff5a4e"] : [50, "#ffd23f"];
    grow += red ? 1 : 3;
    api.score += points;
    api.burst(head.x * CELL + 10, head.y * CELL + 10, colour, 10);
    api.float(Math.min(330, Math.max(30, head.x * CELL + 10)), Math.max(20, head.y * CELL - 6), `+${points}`, red ? "#ffffff" : colour);
    api.sfx(red ? 520 : 780, red ? 780 : 1560, 0.09);
  }
  if (red) {
    eaten++;
    fruit = free(api);
    if (eaten % 5 === 0) gold = { ...free(api), left: 6 };
  } else if (golden) gold = null;
  if (grow > 0) grow--;
  else body.pop();
}

function draw(g) {
  for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) {
    g.fillStyle = (x + y) % 2 ? "#1c3b2e" : "#1f4133";
    g.fillRect(x * CELL, y * CELL, CELL, CELL);
  }
  const ball = (cell, colour, light, r) => {
    const x = cell.x * CELL + 10;
    const y = cell.y * CELL + 11;
    g.fillStyle = "rgb(0 0 0 / 0.25)";
    g.beginPath(); g.ellipse(x, y + r * 0.8, r * 0.9, r * 0.35, 0, 0, 7); g.fill();
    g.fillStyle = colour;
    g.beginPath(); g.arc(x, y, r, 0, 7); g.fill();
    g.fillStyle = light;
    g.beginPath(); g.arc(x - r * 0.35, y - r * 0.35, r * 0.28, 0, 7); g.fill();
    g.strokeStyle = "#9bd35a";
    g.lineWidth = 2.5;
    g.beginPath(); g.moveTo(x, y - r); g.quadraticCurveTo(x + 1, y - r - 4, x + 5, y - r - 4); g.stroke();
  };
  ball(fruit, "#ff5a4e", "#ffc2bb", 8);
  if (gold && (gold.left > 2 || Math.floor(gold.left * 8) % 2)) ball(gold, "#ffd23f", "#fff6cf", 9);

  // The body is one thick line. The head slides between two cells, so the snake never jumps.
  const moved = 1 - Math.max(0, wait) / pace();
  const at = (c) => [c.x * CELL + 10, c.y * CELL + 10];
  const [hx, hy] = at(body[0]);
  const [nx, ny] = at(body[1]);
  const head = [nx + (hx - nx) * moved, ny + (hy - ny) * moved];
  const trace = (wide, colour) => {
    g.strokeStyle = colour;
    g.lineWidth = wide;
    g.lineCap = g.lineJoin = "round";
    g.beginPath();
    g.moveTo(...head);
    body.slice(1).forEach((c) => g.lineTo(...at(c)));
    g.stroke();
  };
  g.save();
  g.translate(0, 3);
  trace(16, "rgb(0 0 0 / 0.22)");
  g.restore();
  trace(16, "#7fd34e");
  trace(6, "#b5ee7d");
  const [dx, dy] = WAYS[way];
  g.fillStyle = "#7fd34e";
  g.beginPath(); g.arc(head[0], head[1], 10, 0, 7); g.fill();
  for (const side of [-1, 1]) {
    const x = head[0] + dx * 3 + dy * side * 5;
    const y = head[1] + dy * 3 + dx * side * 5;
    g.fillStyle = "#ffffff";
    g.beginPath(); g.arc(x, y, 3.4, 0, 7); g.fill();
    g.fillStyle = "#14231b";
    g.beginPath(); g.arc(x + dx * 1.2, y + dy * 1.2, 1.7, 0, 7); g.fill();
  }
}

/** Cells that can be reached from here, counted until it is enough for the body. */
function room(x, y) {
  const seen = new Set([`${x},${y}`]);
  const list = [[x, y]];
  while (list.length && seen.size < body.length + 12) {
    const [a, b] = list.shift();
    for (const [dx, dy] of Object.values(WAYS)) {
      const key = `${a + dx},${b + dy}`;
      if (seen.has(key) || outside(a + dx, b + dy) || taken(a + dx, b + dy)) continue;
      seen.add(key);
      list.push([a + dx, b + dy]);
    }
  }
  return seen.size;
}

/** Goes to the fruit by a way that does not end in itself. */
function demo(input) {
  if (turns.length) return;
  const head = body[0];
  const goal = gold ?? fruit;
  const best = Object.entries(WAYS)
    .map(([key, [dx, dy]]) => ({ key, x: head.x + dx, y: head.y + dy }))
    .filter(({ x, y }) => !outside(x, y) && !taken(x, y))
    .map(({ key, x, y }) => ({ key, cost: Math.abs(goal.x - x) + Math.abs(goal.y - y) + (room(x, y) < body.length ? 1000 : 0) }))
    .sort((a, b) => a.cost - b.cost)[0];
  if (best && best.key !== way) input.pressed.add(best.key);
}

export default { reset, update, draw, demo };

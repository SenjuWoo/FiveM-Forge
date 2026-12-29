// Runner: over the roofs of the city. Up or a tap jumps, twice in the air; down ducks under the ducts.
import { sprite } from "../kit/arcade.js";

const GROUND = 470;
const X = 84;
const GRAVITY = 2300;
const COAT = { h: "#2b1a12", s: "#f0b68c", c: "#e8483f", d: "#b32f2a", p: "#27324f", w: "#f7f3e8" };
const RUN = [
  ["...hhhh...", "..hhhhhh..", "..hssss...", "..hsshs...", "...ssss...", "..cccc....", ".ccccccs..", ".cdccccc..", "..dcccc...", "..cccc....", "..pppp....", ".ppp.pp...", ".pp...pp..", "pp.....ww.", "ww........"],
  ["...hhhh...", "..hhhhhh..", "..hssss...", "..hsshs...", "...ssss...", "..cccc....", "..ccccs...", "..ddccc...", "..dccc....", "..cccc....", "..pppp....", "...ppp....", "..pppp....", "..pp.pp...", "..ww..ww.."],
];
const DUCK = ["......hhhh", ".....hhhhh", "..ccchssss", ".cccccsshs", "cccccccss.", "cddcccs...", ".ppppppp..", "pp..ppwww.", "ww........"];

let art;
let y; // of the feet
let vy;
let jumps;
let low; // seconds the duck lasts
let speed;
let way; // pixels run
let things; // { kind, x, y, w, h }
let coins;
let ahead; // pixels to the next thing
let far; // the houses behind, in three layers

function reset(api) {
  art ??= { run: RUN.map((rows) => sprite(rows, COAT)), duck: sprite(DUCK, COAT) };
  y = GROUND;
  vy = jumps = low = way = 0;
  speed = 210;
  things = [];
  coins = [];
  ahead = 420;
  far = [0, 1, 2].map((layer) => Array.from({ length: 9 }, () => ({ w: 46 + api.roll(50), h: 90 + layer * 60 + api.roll(110), lit: api.roll(1024) })));
}

function place(api) {
  const kind = api.pick(way < 1500 ? ["box", "vent"] : ["box", "vent", "duct", "gap", "tower"]);
  const x = api.W + 40;
  const [w, h, top, high] = {
    box: [34, 34, GROUND - 34, 86],
    vent: [56, 26, GROUND - 26, 86],
    tower: [36, 74, GROUND - 74, 130],
    duct: [90, 200, GROUND - 236, 14],
    gap: [96 + speed * 0.12, 200, GROUND, 130],
  }[kind];
  things.push({ kind, x, y: top, w, h });
  for (let i = 0; i < 3 + api.roll(3); i++) coins.push({ x: x + i * 26 - 20, y: GROUND - high - (kind === "duct" ? 0 : Math.sin((i / 4) * Math.PI) * 22) });
  ahead = 210 + speed * 0.62 + api.roll(200);
}

function update(dt, input, api) {
  speed = Math.min(520, speed + 6 * dt);
  way += speed * dt;
  api.score += speed * dt * 0.05;

  const hole = things.some((t) => t.kind === "gap" && X > t.x + 4 && X < t.x + t.w - 4);
  const standing = !hole && y === GROUND;
  if (standing) jumps = 0;
  if ((input.pressed.has("up") || input.pressed.has("a")) && jumps < 2) {
    if (!standing && !jumps) jumps = 1; // stepped off an edge: only the second jump is left
    jumps++;
    vy = jumps > 1 ? -640 : -760;
    low = 0;
    api.sfx(jumps > 1 ? 420 : 300, jumps > 1 ? 780 : 600, 0.12, "triangle", 0.07);
  }
  if (input.pressed.has("down") || input.y > 0) {
    if (!standing) vy = Math.max(vy, 900);
    low = 0.35;
  }
  low = Math.max(0, low - dt);
  vy += GRAVITY * dt * (vy < 0 && !input.a && input.y >= 0 ? 1.5 : 1); // a short press is a short jump
  const before = y;
  y += vy * dt;
  if (!hole && y >= GROUND && before <= GROUND + 8) {
    if (vy > 700) api.burst(X, GROUND, "#8d93ad", 4, 60);
    y = GROUND;
    vy = 0;
  }

  ahead -= speed * dt;
  if (ahead <= 0) place(api);
  for (const thing of [...things, ...coins]) thing.x -= speed * dt;
  things = things.filter((t) => t.x + t.w > -20);

  const tall = low > 0 ? 24 : 42;
  coins = coins.filter((c) => {
    const got = Math.abs(c.x - X) < 20 && c.y > y - tall - 10 && c.y < y + 8;
    if (got) {
      api.score += 10;
      api.sfx(988, 1319, 0.08, "square", 0.025);
      api.burst(c.x, c.y, "#ffd23f", 5, 90);
    }
    return !got && c.x > -20;
  });
  const hit = things.some((t) => t.kind !== "gap" && X + 10 > t.x && X - 10 < t.x + t.w && y > t.y + 4 && y - tall < t.y + t.h - 4);
  if (hit || y > api.H + 40) {
    api.shake(12);
    api.burst(X, Math.min(y, api.H) - 20, "#e8483f", 18);
    api.sfx(260, 60, 0.35, "sawtooth", 0.06);
    api.over();
  }
}

function houses(g, layer, colour, light) {
  const wide = far[layer].reduce((sum, house) => sum + house.w, 0);
  let x = -((way * (0.12 + layer * 0.16)) % wide);
  for (let round = 0; round < 3; round++) for (const house of far[layer]) {
    if (x < 360 && x + house.w > 0) {
      const top = GROUND + 90 - house.h - (2 - layer) * 90;
      g.fillStyle = colour;
      g.fillRect(x, top, house.w + 1, 900);
      g.fillStyle = light;
      for (let i = 0; i < 18; i++) if ((house.lit >> i % 10) & 1) g.fillRect(x + 8 + (i % 3) * 14, top + 14 + Math.floor(i / 3) * 18, 6, 8);
    }
    x += house.w;
  }
}

const PAINT = {
  box(g, t, x) {
    g.fillStyle = "#c98d4b";
    g.fillRect(x, t.y, t.w, t.h);
    g.fillStyle = "#e2ab68";
    g.fillRect(x, t.y, t.w, 5);
    g.fillStyle = "rgb(0 0 0 / 0.28)";
    for (let top = t.y + 5; top < GROUND - 20; top += 34) { g.fillRect(x + 4, top + 4, t.w - 8, 3); g.fillRect(x + 4, top + 22, t.w - 8, 3); }
  },
  vent(g, t, x) {
    g.fillStyle = "#7d8aa3";
    g.fillRect(x, t.y, t.w, t.h);
    g.fillStyle = "#aab6cc";
    g.fillRect(x, t.y, t.w, 5);
    g.fillStyle = "rgb(0 0 0 / 0.35)";
    for (let i = 0; i < 4; i++) g.fillRect(x + 7 + i * 12, t.y + 10, 6, t.h - 14);
  },
  duct(g, t, x) {
    g.fillStyle = "#5d6c86";
    g.fillRect(x, t.y, t.w, t.h);
    g.fillStyle = "#8393ae";
    g.fillRect(x, t.y, 12, t.h);
    g.fillStyle = "#ffd23f"; // a warning edge: low
    for (let i = 0; i < 6; i++) g.fillRect(x + i * 15 + 3, t.y + t.h - 14, 8, 10);
  },
  gap(g, t, x) {
    g.fillStyle = "#4a2a58";
    g.fillRect(x, GROUND, t.w, 200);
    g.fillStyle = "#120f22";
    g.fillRect(x - 5, GROUND, 5, 200);
    g.fillRect(x + t.w, GROUND, 5, 200);
  },
};
PAINT.tower = PAINT.box;

function draw(g, api) {
  const sky = g.createLinearGradient(0, 0, 0, 480);
  for (const [at, colour] of [[0, "#2a1b52"], [0.45, "#8a3b73"], [0.75, "#f0745a"], [1, "#ffc56b"]]) sky.addColorStop(at, colour);
  g.fillStyle = sky;
  g.fillRect(-10, -10, api.W + 20, api.H + 20);
  g.fillStyle = "#ffe3a3";
  g.beginPath(); g.arc(262, 300, 46, 0, 7); g.fill();
  houses(g, 0, "#a24a6c", "#ffc06e");
  houses(g, 1, "#6b3563", "#ffb45e");
  houses(g, 2, "#3d2450", "#ff9f55");

  g.fillStyle = "#1b1730";
  g.fillRect(-10, GROUND, api.W + 20, api.H);
  g.fillStyle = "#38305a";
  g.fillRect(-10, GROUND, api.W + 20, 6);
  g.fillStyle = "#262042";
  for (let x = -(way % 60); x < api.W; x += 60) for (let row = 0; row < 4; row++) g.fillRect(x + (row % 2) * 30, GROUND + 20 + row * 28, 52, 3);

  const shift = (speed / 60) * api.part;
  for (const t of things) PAINT[t.kind](g, t, t.x - shift);
  for (const c of coins) {
    const turn = Math.abs(Math.cos(api.time * 5 + c.y));
    g.fillStyle = "#ffb11f";
    g.beginPath(); g.ellipse(c.x - shift, c.y, 8 * turn + 1.5, 8, 0, 0, 7); g.fill();
    g.fillStyle = "#fff0b0";
    g.fillRect(c.x - shift - 1.5 * turn, c.y - 4, 3 * turn, 8);
  }
  if (y <= GROUND) {
    g.fillStyle = "rgb(0 0 0 / 0.3)";
    g.beginPath(); g.ellipse(X, GROUND + 4, Math.max(5, 17 - (GROUND - y) * 0.06), 4, 0, 0, 7); g.fill();
  }
  if (low > 0) api.draw(g, art.duck, X, y - 13, 3);
  else api.draw(g, art.run[y < GROUND - 2 ? 0 : Math.floor(way / 26) % 2], X, y - 22, 3);
}

function demo(input) {
  const next = things.filter((t) => t.x + t.w > X - 14).sort((a, b) => a.x - b.x)[0];
  const away = next ? next.x - X : 999;
  const near = 24 + speed * 0.12;
  if (vy >= 0) input.a = false;
  if (away > near) return;
  if (next.kind === "duct") input.pressed.add("down");
  else if (y === GROUND) {
    input.pressed.add("up");
    input.a = true;
  } else if (jumps === 1 && vy > 60 && (next.kind === "gap" || next.kind === "tower") && next.x + next.w > X - 20) input.pressed.add("up");
}

export default { reset, update, draw, demo };

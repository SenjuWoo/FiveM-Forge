// Shooter: waves of ships from above. Yours fires by itself, you only fly. Three lives, and a bomb on b or a second tap.
import { sprite } from "../kit/arcade.js";

const SHIP = sprite([
  ".....ww.....", ".....ww.....", "....wccw....", "....wccw....", "...wwccww...", "...wbbbbw...", "r..wbbbbw..r", "r.wwbbbbww.r", "wwwwbbbbwwww", "wbbwwbbwwbbw", "wbb.wwww.bbw", "w...oyyo...w",
], { w: "#e9f1ff", b: "#4d8dff", c: "#9ff0ff", r: "#ff5470", o: "#ff9d2e", y: "#ffe86b" });
const FOES = {
  drone: { art: sprite(["g..gg..g", "gg.gg.gg", ".gggggg.", "ggkggkgg", "gggggggg", ".g.gg.g.", "g......g"], { g: "#6be38a", k: "#0b1a24" }), life: 1, points: 10, size: 3.2 },
  diver: { art: sprite(["p......p", "pp.pp.pp", "pppppppp", ".pkppkp.", ".pppppp.", "..pppp..", "...pp..."], { p: "#ff6fb5", k: "#2b0b24" }), life: 2, points: 20, size: 3.4 },
  gunner: { art: sprite(["..yyyyyy..", ".yyyyyyyy.", "yykkyykkyy", "yyyyyyyyyy", "oyyyyyyyyo", "o.yyooyy.o", "o..yooy..o", "....oo...."], { y: "#ffc93c", o: "#e2731d", k: "#33180a" }), life: 5, points: 50, size: 3.4 },
};

let ship; // { x, y, lives, safe, power, bombs }
let shots;
let foes;
let rain; // what the enemy fires
let gifts;
let stars;
let wave;
let calm; // seconds to the next wave
let reload;

function reset(api) {
  ship = { x: 180, y: 500, lives: 3, safe: 1.5, power: 1, bombs: 2 };
  shots = [];
  foes = [];
  rain = [];
  gifts = [];
  stars = Array.from({ length: 70 }, () => ({ x: api.random() * 360, y: api.random() * 600, z: 0.3 + api.random() * 0.7 }));
  wave = reload = 0;
  calm = 1;
}

function send(api) {
  wave++;
  const add = (kind, x, y, path) => foes.push({ kind, x, y, from: x, path, life: FOES[kind].life + Math.floor(wave / 6), age: 0, aim: 1 + api.random() * 2 });
  const many = Math.min(12, 4 + wave);
  const shape = wave % 4;
  for (let i = 0; i < many; i++) {
    if (shape === 1) add("drone", 40 + (i % 6) * 56, -20 - Math.floor(i / 6) * 46, "sway");
    if (shape === 2) add("diver", 40 + api.roll(280), -20 - i * 62, "dive");
    if (shape === 3) add("drone", i % 2 ? 60 : 300, -20 - i * 34, "snake");
  }
  if (shape === 0) for (let i = 0; i < Math.min(5, 1 + wave / 4); i++) add("gunner", 70 + i * 74, -30 - i * 30, "hold");
}

function hurt(api) {
  if (ship.safe > 0) return;
  ship.lives--;
  ship.safe = 2.2;
  ship.power = 1;
  api.shake(14);
  api.burst(ship.x, ship.y, "#ffb347", 26, 220);
  api.sfx(240, 50, 0.5, "sawtooth", 0.07);
  if (ship.lives <= 0) api.over();
}

function fall(foe, api) {
  api.score += FOES[foe.kind].points;
  api.burst(foe.x, foe.y, foe.kind === "drone" ? "#6be38a" : foe.kind === "diver" ? "#ff6fb5" : "#ffc93c", 12);
  api.sfx(300 + api.steps % 3 * 40, 90, 0.14, "square", 0.045);
  if (api.random() < (foe.kind === "gunner" ? 0.7 : 0.06)) gifts.push({ x: foe.x, y: foe.y, kind: api.random() < 0.7 ? "power" : "bomb" });
}

function update(dt, input, api) {
  for (const star of stars) if ((star.y += star.z * 150 * dt) > 600) star.y = 0;
  if (input.point) {
    ship.x += (input.point.x - ship.x) * Math.min(1, dt * 14);
    ship.y += (input.point.y - 40 - ship.y) * Math.min(1, dt * 14); // above the finger, or it hides the ship
  } else {
    const slow = input.x && input.y ? 0.71 : 1;
    ship.x += input.x * 270 * slow * dt;
    ship.y += input.y * 270 * slow * dt;
  }
  ship.x = Math.min(342, Math.max(18, ship.x));
  ship.y = Math.min(580, Math.max(120, ship.y));
  ship.safe = Math.max(0, ship.safe - dt);

  if ((reload -= dt) <= 0) {
    reload = 0.16;
    const spread = ship.power === 1 ? [0] : ship.power === 2 ? [-7, 7] : [-12, 0, 12];
    for (const side of spread) shots.push({ x: ship.x + side, y: ship.y - 20, vx: ship.power > 2 ? side * 5 : 0 });
    api.sfx(900, 500, 0.04, "square", 0.012);
  }
  if (input.pressed.has("b") && ship.bombs > 0) {
    ship.bombs--;
    rain = [];
    for (const foe of foes) if (foe.y > -10) foe.life -= 6;
    api.shake(16);
    api.sfx(120, 30, 0.7, "sawtooth", 0.09);
    api.burst(180, 260, "#ffffff", 60, 420);
  }

  if (!foes.length && (calm -= dt) <= 0) {
    send(api);
    calm = 1.1;
  }
  for (const foe of foes) {
    foe.age += dt;
    const fast = 1 + wave * 0.03;
    if (foe.path === "sway") { foe.y += 42 * fast * dt; foe.x = foe.from + Math.sin(foe.age * 1.8) * 26; }
    if (foe.path === "snake") { foe.y += 92 * fast * dt; foe.x = 180 + Math.sin(foe.age * 1.6 + (foe.from > 180 ? Math.PI : 0)) * 140; }
    if (foe.path === "dive") { foe.y += (foe.y < 90 ? 90 : 230) * fast * dt; if (foe.y > 60 && foe.y < 400) foe.x += Math.sign(ship.x - foe.x) * 70 * dt; }
    if (foe.path === "hold") { if (foe.y < 110) foe.y += 80 * dt; foe.x = foe.from + Math.sin(foe.age) * 22; }
    foe.hit = Math.max(0, (foe.hit ?? 0) - dt);
    if (foe.y > 10 && foe.y < 420 && foe.path !== "dive" && (foe.aim -= dt) <= 0) {
      foe.aim = (foe.kind === "gunner" ? 1.2 : 3.2) / fast + api.random();
      const angle = Math.atan2(ship.y - foe.y, ship.x - foe.x);
      for (const turn of foe.kind === "gunner" ? [-0.25, 0, 0.25] : [0]) rain.push({ x: foe.x, y: foe.y + 12, vx: Math.cos(angle + turn) * 165, vy: Math.sin(angle + turn) * 165 });
    }
    if (Math.abs(foe.x - ship.x) < 22 && Math.abs(foe.y - ship.y) < 22) { foe.life = 0; hurt(api); }
  }
  for (const shot of shots) {
    shot.y -= 620 * dt;
    shot.x += shot.vx * dt;
    const foe = foes.find((f) => f.life > 0 && Math.abs(f.x - shot.x) < 18 && Math.abs(f.y - shot.y) < 16);
    if (foe) { foe.life--; foe.hit = 0.07; shot.y = -99; }
  }
  for (const foe of foes) if (foe.life <= 0) fall(foe, api);
  foes = foes.filter((f) => f.life > 0 && f.y < 640);
  shots = shots.filter((s) => s.y > -20);
  rain = rain.filter((r) => {
    r.x += r.vx * dt;
    r.y += r.vy * dt;
    const hit = Math.hypot(r.x - ship.x, r.y - ship.y) < 12;
    if (hit) hurt(api);
    return !hit && r.y < 620 && r.y > -20 && r.x > -20 && r.x < 380;
  });
  gifts = gifts.filter((gift) => {
    gift.y += 95 * dt;
    if (Math.hypot(gift.x - ship.x, gift.y - ship.y) > 28) return gift.y < 620;
    if (gift.kind === "power") ship.power = Math.min(3, ship.power + 1);
    else ship.bombs = Math.min(5, ship.bombs + 1);
    api.score += 25;
    api.sfx(520, 1300, 0.2, "triangle", 0.07);
    return false;
  });
}

function draw(g, api) {
  const sky = g.createLinearGradient(0, 0, 0, 600);
  sky.addColorStop(0, "#0a0a24");
  sky.addColorStop(1, "#24123f");
  g.fillStyle = sky;
  g.fillRect(-20, -20, api.W + 40, api.H + 40);
  for (const star of stars) {
    g.fillStyle = `rgb(200 215 255 / ${star.z})`;
    g.fillRect(star.x, star.y, star.z * 2.4, star.z * 7);
  }
  for (const shot of shots) {
    g.fillStyle = "#aef3ff";
    g.fillRect(shot.x - 2, shot.y - 9, 4, 14);
    g.fillStyle = "#ffffff";
    g.fillRect(shot.x - 1, shot.y - 9, 2, 8);
  }
  for (const foe of foes) {
    const { art, size } = FOES[foe.kind];
    api.draw(g, art, foe.x, foe.y, size * (foe.hit ? 1.16 : 1), foe.path === "snake" ? Math.cos(foe.age * 1.6) * 0.3 : 0);
  }
  for (const r of rain) {
    g.fillStyle = "#ff5470";
    g.beginPath(); g.arc(r.x, r.y, 6, 0, 7); g.fill();
    g.fillStyle = "#ffe3e8";
    g.beginPath(); g.arc(r.x, r.y, 3, 0, 7); g.fill();
  }
  for (const gift of gifts) {
    g.fillStyle = gift.kind === "power" ? "#4d8dff" : "#ff9d2e";
    g.beginPath(); g.roundRect(gift.x - 13, gift.y - 13, 26, 26, 7); g.fill();
    api.text(g, gift.kind === "power" ? "P" : "B", gift.x, gift.y + 1, 18, { align: "center" });
  }
  if (ship.lives > 0 && (ship.safe === 0 || api.steps % 10 < 6)) {
    g.fillStyle = `rgb(255 170 60 / ${0.6 + Math.random() * 0.4})`;
    g.beginPath(); g.moveTo(ship.x - 6, ship.y + 17); g.lineTo(ship.x + 6, ship.y + 17); g.lineTo(ship.x, ship.y + 28 + Math.random() * 9); g.fill();
    api.draw(g, SHIP, ship.x, ship.y, 3);
  }
  for (let i = 0; i < ship.lives; i++) api.draw(g, SHIP, 22 + i * 26, 580, 1.7);
  for (let i = 0; i < ship.bombs; i++) {
    g.fillStyle = "#ff9d2e";
    g.beginPath(); g.arc(340 - i * 18, 580, 6, 0, 7); g.fill();
  }
}

function demo(input) {
  const danger = rain.filter((r) => Math.hypot(r.x - ship.x, r.y - ship.y) < 95).concat(foes.filter((f) => Math.abs(f.x - ship.x) < 34 && ship.y - f.y < 130 && f.y < ship.y + 20))[0];
  const goal = danger ? ship.x + (danger.x >= ship.x ? -80 : 80) : (gifts[0] ?? [...foes].sort((a, b) => b.y - a.y)[0] ?? { x: 180 }).x;
  const to = danger && (goal < 24 || goal > 336) ? 180 : goal;
  input.x = to - ship.x > 6 ? 1 : to - ship.x < -6 ? -1 : 0;
  if (rain.length > 9) input.pressed.add("b");
}

export default { reset, update, draw, demo };

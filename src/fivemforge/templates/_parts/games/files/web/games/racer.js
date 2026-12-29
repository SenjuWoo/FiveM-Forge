// Racer: a winding road from above. Steer, do not touch anybody, reach the next gate before the time is up.
const ROAD = 200; // width
const GATE = 2600; // pixels between two gates
const CAR_Y = 470;
const PAINTS = ["#e8483f", "#3fa7ff", "#f5b82e", "#f2efe6", "#7d5fff", "#2fb67c"];

let x; // of the player
let speed; // pixels a second
let way; // pixels driven
let time;
let cars; // { x, at, v, paint, passed }
let bends; // the road: how far its middle is from the centre, every 40 pixels
let lean; // what the wheel does, -1 to 1
let gates;
let spawn;
let puffs;

function reset(api) {
  bends = [];
  x = 180;
  speed = 120;
  way = lean = gates = puffs = 0;
  time = 20;
  cars = [];
  spawn = 500;
  middle(0, api);
}

/** The middle of the road at a distance; the road grows as it is needed. */
function middle(at, api) {
  const i = at / 40;
  while (bends.length < i + 3) {
    const n = bends.length;
    const last = bends[n - 1] ?? 180;
    const drift = n < 14 ? 0 : (bends[n - 1] - bends[n - 2]) * 0.93 + (api.random() - 0.5) * 7 + (180 - last) * 0.012;
    bends.push(Math.min(262, Math.max(98, last + drift)));
  }
  const n = Math.max(0, Math.floor(i));
  return bends[n] + (bends[n + 1] - bends[n]) * (i - n);
}

function update(dt, input, api) {
  time -= dt;
  const pull = input.point ? Math.max(-1, Math.min(1, (input.point.x - x) / 40)) : input.x;
  lean += (pull - lean) * Math.min(1, dt * 9);
  const here = middle(way, api);
  const off = Math.abs(x - here) > ROAD / 2 - 14;
  const brake = input.y > 0;
  const top = off ? 170 : 520 + Math.min(180, gates * 15);
  speed += brake ? -520 * dt : speed < top ? 170 * dt : -(speed - top) * 3 * dt;
  speed = Math.max(60, speed);
  x += lean * (150 + speed * 0.34) * dt;
  x = Math.min(346, Math.max(14, x));
  way += speed * dt;
  api.score += (speed * dt) / 40;
  if (off && api.steps % 4 === 0) api.burst(x, CAR_Y + 22, "#c9a86a", 1, 60);

  if (way > (gates + 1) * GATE) {
    gates++;
    time = Math.min(30, time + Math.max(5, 9 - gates * 0.35));
    api.score += 100;
    api.float(180, 300, "+100", "#ffd23f", 34);
    [660, 880, 1320].forEach((tone, i) => api.sfx(tone, tone, 0.12, "triangle", 0.07, i * 0.08));
  }
  if (way > spawn) {
    const at = way + 700;
    const lane = api.pick([-1, 0, 1]);
    cars.push({ at, lane, v: 130 + api.roll(120), paint: api.pick(PAINTS) });
    spawn = way + 260 + api.roll(240) - Math.min(120, gates * 12);
  }
  for (const car of cars) {
    car.at += car.v * dt;
    const goal = middle(car.at, api) + car.lane * 62;
    car.x = car.x === undefined ? goal : car.x + (goal - car.x) * Math.min(1, dt * 6);
    const dy = car.at - way;
    if (Math.abs(dy) < 46 && Math.abs(car.x - x) < 26) {
      api.burst(x, CAR_Y - 20, "#ffd9a0", 14);
      api.shake(12);
      api.sfx(180, 60, 0.3, "sawtooth", 0.07);
      time -= 2;
      api.float(x, CAR_Y - 50, "-2 s", "#ff8b7e", 22);
      speed = 90;
      car.at += dy > 0 ? 70 : -70;
      car.v = dy > 0 ? 330 : 60;
      x += Math.sign(x - car.x || 1) * 16;
    } else if (!car.passed && dy < -46) {
      car.passed = true;
      if (Math.abs(car.x - x) < 42) {
        api.score += 25;
        api.float(x, CAR_Y - 40, "+25", "#9fe8ff", 18);
        api.sfx(700, 1100, 0.08, "triangle", 0.05);
      }
    }
  }
  cars = cars.filter((car) => car.at - way > -260 && car.at - way < 1200);
  if (api.steps % 6 === 0) api.sfx(46 + speed * 0.1, 44 + speed * 0.1, 0.12, "sawtooth", 0.012);
  if (time <= 0) {
    api.sfx(400, 80, 0.6, "sawtooth", 0.05);
    api.over();
  }
}

function car(g, px, py, paint, turn, mine) {
  g.save();
  g.translate(px, py);
  g.rotate(turn);
  g.fillStyle = "rgb(0 0 0 / 0.3)";
  g.beginPath(); g.roundRect(-14, -24, 34, 56, 8); g.fill();
  g.fillStyle = "#14161c";
  for (const [wx, wy] of [[-17, -19], [12, -19], [-17, 11], [12, 11]]) g.fillRect(wx, wy, 5, 13);
  g.fillStyle = paint;
  g.beginPath(); g.roundRect(-15, -28, 30, 56, 9); g.fill();
  g.fillStyle = "rgb(255 255 255 / 0.25)";
  g.beginPath(); g.roundRect(-11, -26, 22, 12, 5); g.fill();
  g.fillStyle = "#1c2733";
  g.beginPath(); g.roundRect(-11, -11, 22, 11, 4); g.fill();
  g.beginPath(); g.roundRect(-10, 11, 20, 7, 3); g.fill();
  if (mine) {
    g.fillStyle = "#ffffff";
    g.fillRect(-4, -28, 3, 17); g.fillRect(1, -28, 3, 17); g.fillRect(-4, 0, 3, 11); g.fillRect(1, 0, 3, 11);
  }
  g.fillStyle = "#fff3c4";
  g.fillRect(-13, -28, 7, 4); g.fillRect(6, -28, 7, 4);
  g.fillStyle = "#ff4d4d";
  g.fillRect(-13, 25, 7, 3); g.fillRect(6, 25, 7, 3);
  g.restore();
}

function draw(g, api) {
  const at = way + (speed / 60) * api.part;
  const far = (py) => at + CAR_Y - py; // the distance that is drawn at a height of the screen
  g.fillStyle = "#4e8b4a";
  g.fillRect(-10, -10, api.W + 20, api.H + 20);
  g.fillStyle = "#478144";
  for (let py = -80 + (at % 80); py < api.H; py += 80) g.fillRect(-10, py, api.W + 20, 40);

  const strip = (wide, colour) => {
    g.fillStyle = colour;
    g.beginPath();
    for (let py = -20; py <= api.H + 20; py += 20) g.lineTo(middle(Math.max(0, far(py)), api) - wide / 2, py);
    for (let py = api.H + 20; py >= -20; py -= 20) g.lineTo(middle(Math.max(0, far(py)), api) + wide / 2, py);
    g.fill();
  };
  strip(ROAD + 26, "#d8c79a");
  strip(ROAD + 8, "#f4f0e4");
  strip(ROAD, "#3b3f4a");
  for (let n = Math.floor(far(api.H + 40) / 80); n * 80 < far(-40); n++) {
    if (n < 0) continue;
    const py = CAR_Y - (n * 80 - at);
    g.fillStyle = "#e8d48a";
    for (const lane of [-31, 31]) g.fillRect(middle(n * 80, api) + lane - 2, py - 34, 4, 34);
    const seed = (n * 7919) % 101; // trees: the same place for the same distance
    const side = seed % 2 ? 1 : -1;
    const tx = middle(n * 80, api) + side * (ROAD / 2 + 38 + (seed % 60));
    g.fillStyle = "rgb(0 0 0 / 0.2)";
    g.beginPath(); g.arc(tx + 5, py + 6, 17 + (seed % 9), 0, 7); g.fill();
    g.fillStyle = seed % 3 ? "#2f6b3a" : "#3b7a3f";
    g.beginPath(); g.arc(tx, py, 17 + (seed % 9), 0, 7); g.fill();
    g.fillStyle = "rgb(255 255 255 / 0.12)";
    g.beginPath(); g.arc(tx - 5, py - 6, 8, 0, 7); g.fill();
  }
  const gate = CAR_Y - ((gates + 1) * GATE - at);
  if (gate > -60) {
    const mid = middle((gates + 1) * GATE, api);
    for (let i = 0; i < 10; i++) for (let row = 0; row < 2; row++) {
      g.fillStyle = (i + row) % 2 ? "#ffffff" : "#14161c";
      g.fillRect(mid - ROAD / 2 + i * 20, gate + row * 12, 20, 12);
    }
  }
  for (const c of cars) if (c.x !== undefined) car(g, c.x, CAR_Y - (c.at - at), c.paint, (middle(c.at + 40, api) - middle(Math.max(0, c.at), api)) / 60, false);
  car(g, x, CAR_Y, "#ff7a1a", lean * 0.24, true);

  g.fillStyle = "rgb(10 12 18 / 0.72)";
  g.beginPath(); g.roundRect(10, 10, 92, 44, 10); g.fill();
  g.beginPath(); g.roundRect(258, 10, 92, 44, 10); g.fill();
  api.text(g, Math.max(0, time).toFixed(1), 56, 33, 26, { align: "center", colour: time < 5 ? "#ff8b7e" : "#ffffff" });
  api.text(g, Math.round(speed * 0.36), 304, 33, 26, { align: "center" });
}

function demo(input, step, api) {
  const sight = way + 150;
  let goal = middle(sight, api);
  const near = cars.filter((c) => c.at - way > -40 && c.at - way < 330 && c.v < speed).sort((a, b) => a.at - b.at)[0];
  if (near && Math.abs(near.x - goal) < 48) goal += near.lane > 0 ? -62 : near.lane < 0 ? 62 : step % 1200 < 600 ? 62 : -62;
  input.x = goal - x > 7 ? 1 : goal - x < -7 ? -1 : 0;
}

export default { reset, update, draw, demo };

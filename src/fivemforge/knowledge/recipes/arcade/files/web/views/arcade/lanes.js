const LANES = 3;
const LANE = 100;
const CAR = { width: 46, height: 78 };

/** @param {CanvasRenderingContext2D} ctx @param {import("../arcade.js").Api} api */
export function play(ctx, { width, height, loop, onKey, colour, score, over }) {
  const left = (width - LANES * LANE) / 2;
  const [road, line, mine, glass] = [colour("road"), colour("dim"), colour("amber"), colour("ink")];
  const traffic = ["#6cc7f0", "#ff9b92", "#f5f1e7", "#c79bf2"];
  const bottom = height - CAR.height - 14;
  /** @type {{ y: number, cars: { lane: number, paint: string }[], passed: boolean }[]} */
  const rows = [];
  let lane = 1;
  let x = 1;
  let free = 1; // there is always a way through, at most one lane further
  let speed = 230;
  let driven = 0;
  let passed = 0;
  let ahead = 0;

  onKey((key) => {
    if (key === "ArrowLeft" || key === "a") lane = Math.max(0, lane - 1);
    if (key === "ArrowRight" || key === "d") lane = Math.min(LANES - 1, lane + 1);
  });

  function add() {
    free = Math.min(LANES - 1, Math.max(0, free + Math.floor(Math.random() * 3) - 1));
    const blocked = [0, 1, 2].filter((other) => other !== free && Math.random() < 0.7);
    if (!blocked.length) blocked.push((free + 1) % LANES);
    rows.push({ y: -CAR.height, passed: false, cars: blocked.map((other) => ({ lane: other, paint: traffic[Math.floor(Math.random() * traffic.length)] })) });
  }

  loop((ms) => {
    const step = ms / 1000;
    speed = Math.min(620, speed + 5 * step);
    driven += speed * step;
    ahead -= speed * step;
    if (ahead <= 0) {
      ahead = CAR.height + 90 + speed * 0.35;
      add();
    }
    x += Math.sign(lane - x) * Math.min(Math.abs(lane - x), 9 * step);
    for (const row of rows) {
      row.y += speed * step;
      const beside = row.y + CAR.height - 6 > bottom && row.y + 6 < bottom + CAR.height;
      if (beside && row.cars.some((car) => Math.abs(car.lane - x) * LANE < CAR.width - 6)) return over();
      if (!row.passed && row.y > bottom + CAR.height) {
        row.passed = true;
        score(++passed * 10);
      }
    }
    while (rows.length && rows[0].y > height) rows.shift();
  }, () => {
    /** @param {number} at @param {number} y @param {string} paint */
    const car = (at, y, paint) => {
      const start = left + (at + 0.5) * LANE - CAR.width / 2;
      ctx.fillStyle = paint;
      ctx.beginPath();
      ctx.roundRect(start, y, CAR.width, CAR.height, 9);
      ctx.fill();
      ctx.fillStyle = glass;
      ctx.fillRect(start + 7, y + 20, CAR.width - 14, 13);
      ctx.fillRect(start + 7, y + 56, CAR.width - 14, 9);
    };
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = road;
    ctx.fillRect(left, 0, LANES * LANE, height);
    ctx.fillStyle = line;
    for (let i = 1; i < LANES; i++) {
      for (let y = (driven % 60) - 60; y < height; y += 60) ctx.fillRect(left + i * LANE - 2, y, 4, 30);
    }
    rows.forEach((row) => row.cars.forEach(({ lane: at, paint }) => car(at, row.y, paint)));
    car(x, bottom, mine);
  });
}

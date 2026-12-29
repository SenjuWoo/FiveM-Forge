const CELL = 20;

/** @type {Record<string, [number, number]>} */
const WAYS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1], a: [-1, 0], d: [1, 0], w: [0, -1], s: [0, 1] };

/** @param {CanvasRenderingContext2D} ctx @param {import("../arcade.js").Api} api */
export function play(ctx, { width, height, loop, onKey, colour, score, over }) {
  const columns = width / CELL;
  const rows = height / CELL;
  const [paint, head, fruit] = [colour("good-text"), colour("paper"), colour("amber")];
  /** @type {[number, number][]} */
  const body = [[7, 10], [6, 10], [5, 10]];
  /** @type {[number, number][]} */
  const turns = [];
  let way = WAYS.ArrowRight;
  let eaten = 0;
  let waited = 0;
  let food = place();

  /** @param {number} x @param {number} y */
  const taken = (x, y) => body.some(([a, b]) => a === x && b === y);

  /** @returns {[number, number]} */
  function place() {
    for (;;) {
      const x = Math.floor(Math.random() * columns);
      const y = Math.floor(Math.random() * rows);
      if (!body.some(([a, b]) => a === x && b === y)) return [x, y];
    }
  }

  onKey((key) => {
    const turn = WAYS[key];
    const last = turns.at(-1) ?? way;
    if (turn && turns.length < 2 && turn[0] * last[0] + turn[1] * last[1] === 0) turns.push(turn); // only to the side, never back
  });

  loop((ms) => {
    waited += ms;
    const pace = Math.max(65, 150 - eaten * 3);
    if (waited < pace) return;
    waited -= pace;
    way = turns.shift() ?? way;
    const [x, y] = [body[0][0] + way[0], body[0][1] + way[1]];
    const tail = /** @type {[number, number]} */ (body.pop());
    if (x < 0 || y < 0 || x >= columns || y >= rows || taken(x, y)) return over();
    body.unshift([x, y]);
    if (x !== food[0] || y !== food[1]) return;
    body.push(tail);
    score(++eaten * 10);
    food = place();
  }, () => {
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = fruit;
    ctx.beginPath();
    ctx.arc((food[0] + 0.5) * CELL, (food[1] + 0.5) * CELL, CELL * 0.38, 0, Math.PI * 2);
    ctx.fill();
    body.forEach(([x, y], i) => {
      ctx.fillStyle = i ? paint : head;
      ctx.fillRect(x * CELL + 1, y * CELL + 1, CELL - 2, CELL - 2);
    });
  });
}

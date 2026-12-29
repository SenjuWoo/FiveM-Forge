// The five puzzles. Each function draws into `box` and gives back what the keys do:
//   (box, puzzle, { win(answer), fail(), t }) => { key(name), end() }
// What is right follows from shared/puzzles.lua; the answer is a list the server can check.
import { h, svg } from "./kit/dom.js";
import { post } from "./kit/nui.js";
import { sound } from "./kit/sound.js";

const point = (degrees, r) => [150 + Math.sin((degrees * Math.PI) / 180) * r, 150 - Math.cos((degrees * Math.PI) / 180) * r];
function arc(from, to, r) {
  const [x1, y1] = point(from, r);
  const [x2, y2] = point(to, r);
  return `M${x1.toFixed(2)} ${y1.toFixed(2)}A${r} ${r} 0 ${to - from > 180 ? 1 : 0} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

/** One loop for what moves; time comes from the clock, so it runs the same at every picture rate. */
function loop(draw) {
  let next = requestAnimationFrame(function frame(now) {
    draw(now);
    next = requestAnimationFrame(frame);
  });
  return () => cancelAnimationFrame(next);
}

// ---- timing ---------------------------------------------------------------------------------------------------------------

function timing(box, puzzle, { win, fail, t }) {
  const answer = [];
  const zone = svg("path", { class: "zone" });
  const needle = svg("line", { class: "needle", x1: 150, y1: 24, x2: 150, y2: 62 });
  const marks = puzzle.rounds.map(() => h("i"));
  let started = performance.now();
  const angle = (now) => (((now - started) * puzzle.speed) / 1000) % 360;
  const next = () => {
    const from = puzzle.rounds[answer.length];
    zone.setAttribute("d", arc(from, from + puzzle.width, 107));
    marks.forEach((m, i) => m.classList.toggle("is-on", i < answer.length));
    started = performance.now();
  };
  const press = () => {
    const took = performance.now() - started;
    const at = angle(performance.now());
    const from = puzzle.rounds[answer.length];
    if (at < from - 1 || at > from + puzzle.width + 1) return fail();
    answer.push(Math.round(took));
    sound("tick");
    if (answer.length < puzzle.rounds.length) return next();
    marks.at(-1).classList.add("is-on");
    win(answer);
  };
  box.append(h("div.dial", null,
    svg("svg", { viewBox: "0 0 300 300", "aria-hidden": "true" }, svg("circle", { class: "track", cx: 150, cy: 150, r: 107 }), zone, needle),
    h("button.hit", { type: "button", data: { first: "", quiet: "" }, onclick: press }, h("kbd.k-kbd", null, "E"), t("press_now"))), h("div.marks", { "aria-hidden": "true" }, marks));
  next();
  const end = loop((now) => needle.setAttribute("transform", `rotate(${angle(now).toFixed(2)} 150 150)`));
  return { end, key: (name) => name.toLowerCase() === "e" && press() };
}

// ---- pins ------------------------------------------------------------------------------------------------------------------

function pins(box, puzzle, { win, fail, t }) {
  const answer = [];
  let height = 50;
  let left = puzzle.picks;
  const rods = puzzle.pins.map((_, i) => h("div.rod", { data: { i } }, h("i")));
  const picks = h("p.k-muted", { role: "status" });
  const lift = h("input.k-range", { type: "range", min: 0, max: 100, step: 1, value: 50, "aria-label": t("lift"), data: { first: "" }, oninput: (e) => { height = Number(e.target.value); draw(); } });
  function draw() {
    rods.forEach((rod, i) => {
      rod.classList.toggle("is-on", i === answer.length);
      rod.classList.toggle("is-set", i < answer.length);
      rod.style.setProperty("--y", i < answer.length ? puzzle.pins[i] : i === answer.length ? height : 4);
    });
    const off = Math.abs(height - (puzzle.pins[answer.length] ?? 0));
    rods[answer.length]?.style.setProperty("--shake", String(Math.max(0, 1 - off / 28))); // the nearer, the more it trembles
    picks.textContent = t("picks_left", left);
  }
  const press = () => {
    if (Math.abs(height - puzzle.pins[answer.length]) > puzzle.room) {
      left -= 1;
      sound("error");
      rods[answer.length].animate([{ transform: "translateX(-6px)" }, { transform: "translateX(6px)" }, { transform: "none" }], { duration: 160 });
      if (left === 0) return fail();
      return draw();
    }
    answer.push(height);
    sound("lock");
    if (answer.length === puzzle.pins.length) {
      draw();
      return win(answer);
    }
    height = 0;
    lift.value = 0;
    draw();
  };
  box.append(h("div.cylinder", null, rods), lift, picks, h("button.k-btn.is-go.is-big.is-wide", { type: "button", data: { quiet: "" }, onclick: press }, t("set_pin")));
  draw();
  return { end() {}, key: (name) => (name === "Enter" || name.toLowerCase() === "e") && (press(), true) };
}

// ---- code ------------------------------------------------------------------------------------------------------------------

function code(box, puzzle, { win, fail, t }) {
  let guess = "";
  let tries = 0;
  let busy = false;
  const cells = Array.from({ length: puzzle.length }, () => h("span.cell"));
  const past = h("ol.past.k-scroll");
  const left = h("p.k-muted", { role: "status" });
  const draw = () => {
    cells.forEach((c, i) => { c.textContent = guess[i] ?? ""; c.classList.toggle("is-on", i === guess.length); });
    left.textContent = t("tries_left", puzzle.tries - tries);
  };
  async function type(digit) {
    if (busy || guess.includes(digit)) return;
    guess += digit;
    sound("tick");
    draw();
    if (guess.length < puzzle.length) return;
    busy = true;
    const result = await post("guess", { guess });
    busy = false;
    tries += 1;
    const { place = 0, digit: right = 0, over } = result ?? {};
    past.prepend(h("li", null, h("span.k-num", null, guess), h("span.lamps", { role: "img", "aria-label": t("lamps", place, right) },
      Array.from({ length: puzzle.length }, (_, i) => h(i < place ? "i.is-place" : i < place + right ? "i.is-digit" : "i")))));
    guess = "";
    draw();
    if (place === puzzle.length) win([]);
    else if (over || !result) fail();
    else sound("lock");
  }
  const erase = () => { guess = guess.slice(0, -1); draw(); };
  box.append(h("div.cells", null, cells), h("div.keypad", null, [1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => h("button.k-btn", { type: "button", data: n === 1 ? { first: "", quiet: "" } : { quiet: "" }, onclick: () => type(String(n)) }, n)),
    h("button.k-btn.is-quiet", { type: "button", onclick: erase }, t("erase")), h("button.k-btn", { type: "button", data: { quiet: "" }, onclick: () => type("0") }, 0)),
  past, left);
  draw();
  return { end() {}, key: (name) => (/^\d$/.test(name) ? (type(name), true) : name === "Backspace" && (erase(), true)) };
}

// ---- wires -----------------------------------------------------------------------------------------------------------------

const COLOURS = ["#e5484d", "#4c9ffe", "#f5c84b", "#45b872", "#b57be8", "#f08a3c", "#e6e6e6"];
const SIGNS = ["▲", "●", "■", "◆", "✚", "▼", "★"]; // not everybody sees the colours

function wires(box, puzzle, { win, fail, t }) {
  const count = puzzle.order.length; // the socket at place i on the right belongs to the wire puzzle.order[i]
  const answer = Array(count).fill(0);
  let held = 0;
  let dragging = false;
  const lines = svg("svg", { class: "lines", viewBox: `0 0 100 ${count * 20}`, preserveAspectRatio: "none", "aria-hidden": "true" });
  const y = (i) => i * 20 + 10;
  const curve = (a, b, x = 100) => `M0 ${a}C40 ${a} ${x - 40} ${b} ${x} ${b}`;
  const plug = (colour, i, side) => h("button.plug", { type: "button", style: { "--c": COLOURS[colour - 1] }, data: { side, i, quiet: "", ...(side === "left" && i === 0 ? { first: "" } : {}) }, "aria-label": t("wire", colour),
    onclick: () => (side === "left" ? take(i + 1) : join(i)) }, SIGNS[colour - 1]);
  const left = Array.from({ length: count }, (_, i) => plug(i + 1, i, "left"));
  const right = puzzle.order.map((colour, i) => plug(colour, i, "right"));

  function draw(loose) {
    left.forEach((p, i) => { p.classList.toggle("is-on", held === i + 1); p.disabled = answer.includes(i + 1); });
    right.forEach((p, i) => (p.disabled = answer[i] > 0));
    lines.replaceChildren(...answer.map((colour, i) => colour && svg("path", { d: curve(y(colour - 1), y(i)), stroke: COLOURS[colour - 1] })).filter(Boolean),
      ...(loose ? [svg("path", { d: curve(y(held - 1), loose.y, loose.x), stroke: COLOURS[held - 1] })] : []));
  }
  function take(colour) {
    if (answer.includes(colour)) return;
    held = colour;
    sound("tick");
    draw();
  }
  function join(i) {
    if (!held || answer[i]) return;
    if (puzzle.order[i] !== held) return fail();
    answer[i] = held;
    held = 0;
    sound("lock");
    draw();
    if (answer.every(Boolean)) win(answer);
    else left.find((p) => !p.disabled)?.focus();
  }
  const down = (e) => {
    const from = e.target.closest?.(".plug[data-side=left]");
    if (from && !from.disabled) { take(Number(from.dataset.i) + 1); dragging = true; }
  };
  const move = (e) => {
    if (!dragging || !held) return;
    const b = lines.getBoundingClientRect();
    draw({ x: Math.max(0, Math.min(100, ((e.clientX - b.left) / b.width) * 100)), y: ((e.clientY - b.top) / b.height) * count * 20 });
  };
  const up = (e) => {
    if (!dragging) return;
    dragging = false;
    const to = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".plug[data-side=right]");
    if (to) join(Number(to.dataset.i));
    else draw();
  };
  addEventListener("pointerdown", down);
  addEventListener("pointermove", move);
  addEventListener("pointerup", up);
  box.append(h("div.board", { style: { "--count": count } }, h("div.plugs", null, left), lines, h("div.plugs", null, right)));
  draw();
  return { end() { removeEventListener("pointerdown", down); removeEventListener("pointermove", move); removeEventListener("pointerup", up); }, key: () => false };
}

// ---- sequence ---------------------------------------------------------------------------------------------------------------

function sequence(box, puzzle, { win, fail, t }) {
  const answer = [];
  let ready = false;
  let ended = false;
  const pads = Array.from({ length: 9 }, (_, i) => h("button.pad", { type: "button", disabled: true, "aria-label": String(i + 1), data: i === 0 ? { first: "", quiet: "" } : { quiet: "" }, onclick: () => press(i) }, h("small", null, i + 1)));
  const say = h("p.k-muted", { role: "status" }, t("watch"));
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  const light = async (i, ms) => {
    pads[i].classList.add("is-lit");
    sound("tick");
    await wait(ms);
    pads[i].classList.remove("is-lit");
  };
  function press(i) {
    if (!ready) return;
    light(i, 140);
    if (puzzle.steps[answer.length] !== i) return fail();
    answer.push(i);
    if (answer.length === puzzle.steps.length) win(answer);
  }
  box.append(h("div.pads", null, pads), say);
  (async () => {
    await wait(600);
    for (const step of puzzle.steps) {
      if (ended) return;
      await light(step, puzzle.pace);
      await wait(90);
    }
    if (ended) return;
    ready = true;
    pads.forEach((p) => (p.disabled = false));
    say.textContent = t("repeat");
    pads[0].focus();
  })();
  return { end() { ended = true; }, key: (name) => /^[1-9]$/.test(name) && (press(Number(name) - 1), true) };
}

export const PUZZLES = { timing, pins, code, wires, sequence };

import { t } from "../../nui.js";

const SVG = "http://www.w3.org/2000/svg";
/** @param {string} tag @param {Record<string, string | number>} props @param {string} [text] */
function s(tag, props, text) {
  const e = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(props)) e.setAttribute(key, String(value));
  if (text !== undefined) e.textContent = text;
  return e;
}

/** @param {HTMLElement} field @param {{ numbers: number[] }} puzzle @param {import("../minigame.js").Api} api */
export function play(field, puzzle, api) {
  const drawing = s("svg", { viewBox: "0 0 300 200", class: "draw" });
  const dial = s("g", {});
  dial.append(s("circle", { cx: 0, cy: 0, r: 84, fill: "#2c3237", stroke: "#7b838a", "stroke-width": 3 }));
  for (let i = 0; i < 40; i++) {
    const tick = s("g", { transform: `rotate(${i * 9})` });
    tick.append(s("line", { x1: 0, y1: -82, x2: 0, y2: i % 5 ? -76 : -70, stroke: "#f5f1e7", "stroke-width": i % 5 ? 1 : 2 }));
    if (i % 5 === 0) tick.append(s("text", { x: 0, y: -60 }, String(i)));
    dial.append(tick);
  }
  dial.append(s("circle", { cx: 0, cy: 0, r: 26, fill: "#f5f1e7" }), s("rect", { x: -4, y: -24, width: 8, height: 30, rx: 2, fill: "#14171a" }));
  const found = puzzle.numbers.map((_, i) => s("circle", { cx: 262, cy: 60 + i * 24, r: 7, fill: "none", stroke: "#bdb9ad", "stroke-width": 2 }));
  drawing.append(s("path", { d: "M150 4l-7 -10h14z", fill: "#ffb81c", transform: "translate(0 8)" }), dial, ...found);
  field.append(drawing);
  api.hint(["← →", t("game_turn")], ["Space", t("game_press")]);
  /** @type {number[]} */
  const answer = [];
  let at = 0;
  let jump = 0;

  function draw() {
    dial.setAttribute("transform", `translate(150 104) rotate(${-at * 9 + jump})`);
  }

  /** @param {number} step */
  function turn(step) {
    at = (at + step + 40) % 40;
    // The right number gives a little: seen as a jerk of the dial and heard as a deeper click.
    jump = at === puzzle.numbers[answer.length] ? 5 : 0;
    draw();
    if (jump) setTimeout(() => ((jump = 0), draw()), 130);
  }

  function press() {
    if (at !== puzzle.numbers[answer.length]) return api.fail();
    found[answer.length].setAttribute("fill", "#6fdba8");
    answer.push(at);
    if (answer.length === puzzle.numbers.length) api.finish(answer);
  }

  let since = 0;
  api.frame((ms) => {
    const step = Number(api.held.has("ArrowRight")) - Number(api.held.has("ArrowLeft"));
    if (!step || ms - since < 110) return;
    since = ms;
    turn(step);
  });
  api.onKey((key) => {
    if (key === " " || key === "Enter") press();
    else if (key.startsWith("Arrow") && !api.held.size) turn(key === "ArrowRight" ? 1 : -1); // controller
  });
  field.addEventListener("wheel", (event) => turn(event.deltaY > 0 ? 1 : -1), { signal: api.signal, passive: true });
  drawing.addEventListener("click", press, { signal: api.signal });
  draw();
}

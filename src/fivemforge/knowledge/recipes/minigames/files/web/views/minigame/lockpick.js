import { h } from "../../dom.js";
import { t } from "../../nui.js";

const SVG = "http://www.w3.org/2000/svg";
/** @param {string} tag @param {Record<string, string | number>} props */
function s(tag, props) {
  const e = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(props)) e.setAttribute(key, String(value));
  return e;
}

/** @param {HTMLElement} field @param {{ pins: number[], width: number, strength: number }} puzzle @param {import("../minigame.js").Api} api */
export function play(field, puzzle, api) {
  const drawing = s("svg", { viewBox: "0 0 300 200", class: "draw" });
  const pick = s("g", {});
  pick.append(s("path", { d: "M0 0V-88M-5 -88h10l-2 -14h-6z", stroke: "#f5f1e7", "stroke-width": 4, fill: "#f5f1e7" }));
  const core = s("g", {});
  core.append(s("circle", { cx: 0, cy: 0, r: 34, fill: "#ffb81c" }), s("path", { d: "M-5 -16h10l3 34h-16z", fill: "#14171a" }));
  drawing.append(s("path", { d: "M46 130a104 104 0 0 1 208 0", stroke: "#434b52", "stroke-width": 10, fill: "none" }),
    s("circle", { cx: 150, cy: 130, r: 54, fill: "#2c3237", stroke: "#7b838a", "stroke-width": 3 }));
  const holder = s("g", { transform: "translate(150 130)" });
  holder.append(core, pick);
  drawing.append(holder);
  const strength = h("i");
  const steps = puzzle.pins.map(() => h("i"));
  field.append(drawing, h("div.timing", null, h("div.steps", { "aria-hidden": "true" }, steps)), h("div.bar.strength", null, strength));
  api.hint(["← →", t("game_move")], ["Space", t("game_turn")]);

  /** @type {number[]} */
  const answer = [];
  let angle = 90;
  let health = puzzle.strength;
  let turned = 0;
  let pressed = false; // mouse button, or the button of the controller, which switches
  let last = 0;

  const off = () => Math.max(0, Math.abs(angle - puzzle.pins[answer.length]) - puzzle.width / 2);

  const { signal } = api;
  api.onKey((key) => {
    if (key === "Enter" && !api.held.size) pressed = !pressed;
    else if (key.startsWith("Arrow") && !api.held.size) angle = Math.min(180, Math.max(0, angle + (key === "ArrowRight" ? 6 : -6)));
  });
  field.addEventListener("pointermove", (event) => {
    if (pressed) return;
    const box = drawing.getBoundingClientRect();
    angle = Math.min(180, Math.max(0, ((event.clientX - box.left) / box.width) * 200 - 10));
  }, { signal });
  field.addEventListener("pointerdown", () => (pressed = true), { signal });
  addEventListener("pointerup", () => (pressed = false), { signal });

  api.frame((ms) => {
    const passed = Math.min(50, ms - last) / 1000;
    last = ms;
    const turning = pressed || api.held.has(" ");
    const moving = Number(api.held.has("ArrowRight")) - Number(api.held.has("ArrowLeft"));
    if (!turning) angle = Math.min(180, Math.max(0, angle + moving * 70 * passed));
    const limit = 90 * Math.max(0, 1 - off() / 45); // the nearer the pick, the farther it turns
    if (turning && turned < limit) turned = Math.min(limit, turned + 220 * passed);
    else if (!turning) turned = Math.max(0, turned - 400 * passed);
    const stuck = turning && turned >= limit && limit < 90;
    if (stuck) health -= passed * 2;
    strength.style.transform = `scaleX(${Math.max(0, health / puzzle.strength)})`;
    pick.setAttribute("transform", `rotate(${angle - 90 + (stuck ? Math.sin(ms / 18) * 3 : 0)})`);
    core.setAttribute("transform", `rotate(${turned})`);
    if (health <= 0) return api.fail();
    if (turned >= 90) {
      steps[answer.length].classList.add("full");
      answer.push(angle);
      turned = 0;
      pressed = false;
      api.held.delete(" ");
      if (answer.length === puzzle.pins.length) api.finish(answer);
    }
  });
}

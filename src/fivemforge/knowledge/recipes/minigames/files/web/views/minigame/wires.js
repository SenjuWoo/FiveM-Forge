import { h } from "../../dom.js";

// Every wire has a colour and a sign, so nobody has to tell colours apart.
const WIRES = [["#e8590c", "A"], ["#4dabf7", "B"], ["#ffd43b", "C"], ["#69db7c", "D"], ["#e599f7", "E"], ["#f1f3f5", "F"], ["#3bc9db", "G"], ["#ff8787", "H"]];
const SVG = "http://www.w3.org/2000/svg";

/** @param {HTMLElement} field @param {{ left: number[], right: number[] }} puzzle @param {import("../minigame.js").Api} api */
export function play(field, puzzle, api) {
  const drawing = document.createElementNS(SVG, "svg");
  /** @type {(number | null)[]} */
  const answer = puzzle.left.map(() => null);
  let chosen = 0;

  /** @param {number} wire @param {string} side @param {() => void} click */
  const end = (wire, side, click) =>
    h(`button.${side}`, { type: "button", style: `--wire: ${WIRES[wire - 1][0]}`, "aria-label": `${side} ${WIRES[wire - 1][1]}`, onclick: click }, WIRES[wire - 1][1]);
  const left = puzzle.left.map((wire, i) => end(wire, "left", () => choose(i)));
  const right = puzzle.right.map((wire, i) => end(wire, "right", () => connect(i)));
  field.append(drawing, ...left.flatMap((button, i) => [button, right[i]]));

  /** @param {number} i */
  function choose(i) {
    chosen = i;
    left.forEach((button, k) => button.setAttribute("aria-pressed", String(k === i)));
  }

  /** @param {number} to */
  function connect(to) {
    const taken = answer.indexOf(to);
    if (taken >= 0) answer[taken] = null;
    answer[chosen] = to;
    draw();
    const free = answer.indexOf(null);
    if (free >= 0) choose(free);
    else api.finish(answer.map((i) => Number(i) + 1));
  }

  function draw() {
    const box = field.getBoundingClientRect();
    drawing.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
    drawing.replaceChildren(...answer.flatMap((to, i) => {
      if (to === null) return [];
      const a = left[i].getBoundingClientRect();
      const b = right[to].getBoundingClientRect();
      const [x1, y1, x2, y2] = [a.right - box.left, a.top + a.height / 2 - box.top, b.left - box.left, b.top + b.height / 2 - box.top];
      const path = document.createElementNS(SVG, "path");
      path.setAttribute("d", `M${x1} ${y1}C${x1 + 90} ${y1} ${x2 - 90} ${y2} ${x2} ${y2}`);
      path.style.stroke = WIRES[puzzle.left[i] - 1][0];
      return [path];
    }));
  }
  choose(0);
}

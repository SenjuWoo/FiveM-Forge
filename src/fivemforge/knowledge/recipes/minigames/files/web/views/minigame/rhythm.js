import { h } from "../../dom.js";
import { t } from "../../nui.js";

const KEYS = ["ArrowLeft", "ArrowDown", "ArrowUp", "ArrowRight"];
const SIGNS = ["←", "↓", "↑", "→"];
const FALL = 1500; // ms from the top to the line
const LINE = 20 / 23; // where the line is, see .line in minigame.css
const SVG = "http://www.w3.org/2000/svg";

/** An arrow that points left, turned to its lane. @param {number} lane */
function arrow(lane) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.style.setProperty("--turn", `${[0, -90, 90, 180][lane - 1]}deg`);
  const path = document.createElementNS(SVG, "path");
  path.setAttribute("d", "M20 12H4m7-7-7 7 7 7");
  svg.append(path);
  return svg;
}

/** @param {HTMLElement} field @param {{ notes: { at: number, lane: number }[], window: number, need: number }} puzzle @param {import("../minigame.js").Api} api */
export function play(field, puzzle, api) {
  const lanes = h("div.lanes", null, h("div.line"), SIGNS.map((sign, i) => h("span.key", { style: `left: ${i * 5}rem`, "aria-label": sign }, arrow(i + 1))));
  const notes = puzzle.notes.map(({ lane }) => h("div.note", { style: `left: ${(lane - 1) * 5}rem`, hidden: true }, arrow(lane)));
  lanes.append(...notes);
  field.append(lanes);
  api.hint([SIGNS.join(" "), t("game_press")]);
  const answer = puzzle.notes.map(() => 0);
  let now = 0;
  let missed = 0;

  /** @param {number} lane */
  function press(lane) {
    let best = -1;
    puzzle.notes.forEach((note, i) => {
      if (note.lane === lane && !answer[i] && Math.abs(note.at - now) <= puzzle.window && (best < 0 || Math.abs(note.at - now) < Math.abs(puzzle.notes[best].at - now))) best = i;
    });
    if (best < 0) return;
    answer[best] = now;
    notes[best].classList.add("hit");
  }

  api.onKey((key) => KEYS.includes(key) && press(KEYS.indexOf(key) + 1));
  lanes.addEventListener("pointerdown", (event) => press(Math.min(4, Math.floor(((event.clientX - lanes.getBoundingClientRect().left) / lanes.clientWidth) * 4) + 1)), { signal: api.signal });
  api.frame((ms) => {
    now = ms;
    const line = lanes.clientHeight * LINE;
    missed = 0;
    puzzle.notes.forEach((note, i) => {
      const share = 1 - (note.at - ms) / FALL;
      notes[i].hidden = share < 0 || share > 1.2;
      notes[i].style.transform = `translateY(${share * line - notes[i].clientHeight / 2}px)`;
      if (!answer[i] && ms > note.at + puzzle.window) {
        missed++;
        notes[i].classList.add("miss");
      }
    });
    if (missed > puzzle.notes.length - puzzle.need) return api.fail();
    if (ms > puzzle.notes[puzzle.notes.length - 1].at + puzzle.window) api.finish(answer);
  });
}

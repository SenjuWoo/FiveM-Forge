import { h } from "../../dom.js";
import { t } from "../../nui.js";

/** @param {HTMLElement} field @param {{ fields: { from: number, width: number }[], period: number }} puzzle @param {import("../minigame.js").Api} api */
export function play(field, puzzle, api) {
  const zone = h("div.zone");
  const mark = h("div.mark");
  const steps = puzzle.fields.map(() => h("i"));
  field.append(h("div.steps", { "aria-hidden": "true" }, steps), h("div.track", null, zone, mark));
  api.hint(["Space", t("game_press")]);
  /** @type {number[]} */
  const answer = [];
  let now = 0;

  function next() {
    const { from, width } = puzzle.fields[answer.length];
    zone.style.left = `${from * 100}%`;
    zone.style.width = `${width * 100}%`;
  }

  const place = () => {
    const at = (now % (puzzle.period * 2)) / puzzle.period;
    return at <= 1 ? at : 2 - at;
  };

  function press() {
    const { from, width } = puzzle.fields[answer.length];
    if (place() < from || place() > from + width) return api.fail();
    steps[answer.length].classList.add("full");
    answer.push(now);
    if (answer.length === puzzle.fields.length) api.finish(answer);
    else next();
  }

  api.frame((ms) => {
    now = ms;
    mark.style.left = `${place() * 100}%`;
  });
  api.onKey((key) => (key === " " || key === "Enter") && press());
  field.addEventListener("pointerdown", press, { signal: api.signal });
  next();
}

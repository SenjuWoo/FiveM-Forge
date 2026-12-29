import { h } from "../../dom.js";
import { t } from "../../nui.js";

/** @param {HTMLElement} field @param {{ tries: number }} puzzle @param {import("../minigame.js").Api} api */
export function play(field, puzzle, api) {
  const guess = [1, 1, 2, 2];
  let at = 0;
  let asking = false;
  const digits = guess.map((_, i) => h("button.digit", { type: "button", tabindex: "-1", onclick: () => ((at = i), turn(1)) }));
  const left = h("span.hint");
  const list = h("ol", { "aria-live": "polite" });
  field.append(h("div.entry", null, digits, h("button.btn.go", { type: "button", tabindex: "-1", onclick: ask }, t("game_code_try")), left), list);
  api.hint(["↑ ↓", "1 - 6"], ["← →", t("game_move")], ["Enter", t("game_code_try")]);

  /** @param {number} [remaining] */
  function draw(remaining = puzzle.tries) {
    digits.forEach((button, i) => {
      button.textContent = String(guess[i]);
      button.setAttribute("aria-current", String(i === at));
    });
    left.textContent = `${remaining} / ${puzzle.tries}`;
  }

  let remaining = puzzle.tries;
  /** @param {number} step */
  function turn(step) {
    guess[at] = ((guess[at] - 1 + step + 6) % 6) + 1;
    draw(remaining);
  }

  async function ask() {
    if (asking) return;
    asking = true;
    const tried = guess.join("");
    const hint = await api.guess(guess);
    asking = false;
    if (!hint || api.signal.aborted) return;
    remaining = hint.left;
    list.append(h("li", null, tried, h("span.dots", { "aria-label": `${hint.right} / ${hint.near}` },
      Array.from({ length: hint.right }, () => h("i.full")), Array.from({ length: hint.near }, () => h("i")))));
    draw(remaining);
    if (hint.right === 4) api.finish(true);
    else if (remaining <= 0) api.fail();
  }

  api.onKey((key) => {
    if (key === "ArrowUp" || key === "ArrowDown") turn(key === "ArrowUp" ? 1 : -1);
    else if (key === "ArrowLeft" || key === "ArrowRight") at = (at + (key === "ArrowRight" ? 1 : 3)) % 4;
    else if (/^[1-6]$/.test(key)) {
      guess[at] = Number(key);
      at = Math.min(3, at + 1);
    } else if (key === "Enter") return void ask();
    draw(remaining);
  });
  draw();
}

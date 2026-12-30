import { h, icon } from "./kit/dom.js";
import { focusFirst, listen, post, start, t } from "./kit/nui.js";
import { win } from "./kit/parts.js";
import { sound } from "./kit/sound.js";
import { PUZZLES } from "./puzzles.js";

const app = document.getElementById("app");
await start();

const ICONS = { timing: "target", pins: "lock", code: "hash", wires: "plug", sequence: "grid-dots" };
let puzzle = null;
let clock = 0;

function end(ok, answer) {
  if (!puzzle) return;
  puzzle.end();
  puzzle = null;
  clearTimeout(clock);
  sound(ok ? "success" : "error");
  const box = app.querySelector(".k-win");
  box.classList.add(ok ? "is-won" : "is-lost");
  box.append(h("div.result", { role: "status" }, icon(ok ? "lock-open" : "lock"), h("strong", null, t(ok ? "open" : "failed"))));
  setTimeout(() => post("done", { answer: ok ? answer : false }), 1000);
}

addEventListener("keydown", (event) => {
  if (!puzzle || !puzzle.key(event.key)) return;
  event.preventDefault();
  event.stopImmediatePropagation();
}, true);

listen({
  open(data) {
    puzzle?.end();
    const box = h("div.puzzle");
    app.replaceChildren(win({
      title: t(data.game), sub: t(`${data.game}_how`), icon: ICONS[data.game], width: "30rem",
      body: h("div.k-body.k-stack", null, box),
      foot: h("span.k-bar.time", { role: "timer", "aria-label": t("seconds", data.seconds), style: { "--time": `${data.seconds}s` } }, h("i")),
    }));
    app.hidden = false;
    sound("open");
    puzzle = PUZZLES[data.game](box, data.puzzle, { win: (answer) => end(true, answer), fail: () => end(false), t });
    clearTimeout(clock);
    clock = setTimeout(() => end(false), data.seconds * 1000);
    (box.querySelector("[data-first]:not(:disabled)") ?? app.querySelector(".k-x")).focus();
  },
  close() {
    puzzle?.end();
    puzzle = null;
    clearTimeout(clock);
    app.hidden = true;
    app.replaceChildren();
  },
});

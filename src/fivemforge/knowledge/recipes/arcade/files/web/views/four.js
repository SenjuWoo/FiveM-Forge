// Four in a row. The server holds the board; a press only says which column.
import { h, keys } from "../dom.js";
import { post, t } from "../nui.js";

/** @typedef {{ board: number[], turn: number, side: number, names: string[], seconds: number, over?: boolean, winner?: number, cells?: number[] }} State */

/** @param {HTMLElement} root @param {State} first */
export function open(root, first) {
  const status = h("p.turn", { role: "status" });
  const time = h("i");
  const cells = Array.from({ length: 42 }, () => h("i"));
  const columns = Array.from({ length: 7 }, (_, c) => h("button", { type: "button", "aria-label": t("arcade_column", c + 1), onclick: () => post("fourDrop", { column: c + 1 }) },
    cells.slice(c * 6, c * 6 + 6).reverse())); // row 1 lies at the bottom
  const [one, two] = [1, 2].map((side) => h("span", { class: `name side${side}` }));
  root.append(h("div.stage", null, h("main.window.four", { role: "dialog", "aria-label": t("arcade_four") },
    h("header.sign.head", null, h("h1", null, t("arcade_four"))),
    h("div.body", null, h("div.names", null, one, two), h("div.board", null, columns), h("div.bar", null, time)),
    h("footer.foot", null, keys(["← →", t("arcade_choose")], ["Enter", t("arcade_put")], ["Esc", t("arcade_quit")]), status))));

  let began = 0;
  let frame = 0;
  let seconds = first.seconds;
  function tick() {
    time.style.transform = `scaleX(${Math.max(0, 1 - (performance.now() - began) / (seconds * 1000))})`;
    frame = requestAnimationFrame(tick);
  }

  /** @param {State} state */
  function show(state) {
    const mine = !state.over && state.turn === state.side;
    [one, two].forEach((name, i) => {
      name.textContent = state.names[i];
      name.toggleAttribute("aria-current", !state.over && state.turn === i + 1);
    });
    state.board.forEach((side, i) => (cells[i].className = `${side ? `side${side}` : ""}${state.cells?.includes(i + 1) ? " won" : ""}`));
    columns.forEach((column, c) => (column.ariaDisabled = String(!mine || state.board[c * 6 + 5] !== 0)));
    status.textContent = state.over
      ? t(!state.winner ? "arcade_draw" : state.winner === state.side ? "arcade_won" : "arcade_lost")
      : t(mine ? "arcade_you" : "arcade_wait");
    seconds = state.seconds;
    began = performance.now();
    cancelAnimationFrame(frame);
    if (state.over) time.style.transform = "scaleX(0)";
    else tick();
  }
  show(first);
  return { update: show, close: () => cancelAnimationFrame(frame) };
}

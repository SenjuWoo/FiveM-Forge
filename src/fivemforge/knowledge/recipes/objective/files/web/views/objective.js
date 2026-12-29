// The card with what to do now. It lies on the screen while the player plays, so it never takes the mouse.
import { h } from "../dom.js";

/** @typedef {{ title: string, text: string, step?: string, seconds?: number, bar?: number }} Card */

/** @param {HTMLElement} root @param {Card} first */
export function open(root, first) {
  const [title, step, text, time, bar] = [h("h2"), h("span.step"), h("p"), h("span.plate"), h("i")];
  const track = h("div.bar", null, bar);
  root.append(h("section.objective", { role: "status" }, h("header.sign", null, title, step), h("div.what", null, text, time), track));
  let ends = 0;

  function tick() {
    const left = Math.max(0, Math.round((ends - Date.now()) / 1000));
    time.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
    time.classList.toggle("late", left <= 30);
  }

  /** @param {Card} card */
  function update(card) {
    title.textContent = card.title;
    step.textContent = card.step ?? "";
    text.textContent = card.text;
    time.hidden = card.seconds == null;
    ends = Date.now() + (card.seconds ?? 0) * 1000;
    track.hidden = card.bar == null;
    bar.style.transform = `scaleX(${Math.min(1, Math.max(0, card.bar ?? 0))})`;
    tick();
  }
  const timer = setInterval(tick, 1000);
  update(first);
  return { update, close: () => clearInterval(timer) };
}

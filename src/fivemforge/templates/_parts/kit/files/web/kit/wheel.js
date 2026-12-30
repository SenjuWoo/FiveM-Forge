// A wheel of fields around a middle: mouse, number keys, arrows and the stick of a controller.
// @ts-check
import { h, icon, svg } from "./dom.js";
import { sound } from "./sound.js";

/** @typedef {{ id: number, label: string, icon: string, text?: string, disabled?: boolean, items?: Field[] }} Field */

const R = 250; // the drawing is 500 wide
const INNER = 98;
const at = (/** @type {number} */ angle, /** @type {number} */ r) => [R + Math.sin(angle) * r, R - Math.cos(angle) * r].map((n) => n.toFixed(2)).join(" ");

/** A piece of a ring from one angle to another. */
const piece = (/** @type {number} */ a, /** @type {number} */ b) => {
  const big = b - a > Math.PI ? 1 : 0;
  return `M${at(a, INNER)}L${at(a, R)}A${R} ${R} 0 ${big} 1 ${at(b, R)}L${at(b, INNER)}A${INNER} ${INNER} 0 ${big} 0 ${at(a, INNER)}Z`;
};

/**
 * @param {{ items: Field[], pick: (field: Field) => void, middle: { title: string, text: string, back?: () => void } }} what
 */
export function wheel({ items, pick, middle }) {
  const share = (Math.PI * 2) / items.length;
  const gap = items.length > 1 ? 0.018 : 0;
  let on = -1;
  const fields = items.map((item, i) => {
    const from = (i - 0.5) * share + gap;
    const to = (i + 0.5) * share - gap;
    // One field alone is a whole ring, which one arc cannot draw.
    const path = items.length === 1 ? [piece(0, Math.PI), piece(Math.PI, Math.PI * 2 - 0.0001)] : [piece(from, to)];
    return svg("g", { class: "k-field-of", "data-i": i }, path.map((d) => svg("path", { d })));
  });
  const names = items.map((item, i) => {
    const r = 11.1; // rem from the middle
    const angle = i * share;
    return h(`div.k-spoke${item.disabled ? ".is-off" : ""}`, { style: { transform: `translate(-50%, -50%) translate(${(Math.sin(angle) * r).toFixed(3)}rem, ${(-Math.cos(angle) * r).toFixed(3)}rem)` } },
      icon(item.icon), h("span", null, item.label));
  });
  const title = h("strong");
  const text = h("small");
  const hub = h("button.k-hub", { type: "button", "aria-live": "polite", data: { first: "" }, onclick: () => (on >= 0 ? choose() : middle.back?.()) }, title, text);
  const element = h("div.k-wheel", { role: "menu", onclick: (/** @type {any} */ e) => {
    if (!e.target.closest(".k-field-of, .k-spoke")) return;
    pointer(e.clientX, e.clientY); // the wheel may have opened under a mouse that never moved
    choose();
  } },
    svg("svg", { class: "k-ringplate", viewBox: `0 0 ${R * 2} ${R * 2}`, "aria-hidden": "true" }, fields), names, hub);

  function point(/** @type {number} */ next) {
    if (next === on) return;
    on = next;
    fields.forEach((f, i) => f.classList.toggle("is-on", i === on && !items[i].disabled));
    names.forEach((n, i) => n.classList.toggle("is-on", i === on && !items[i].disabled));
    const item = items[on];
    title.textContent = item?.label ?? middle.title;
    text.textContent = item ? item.text ?? "" : middle.text;
    if (item) sound("tick");
  }
  function choose() {
    if (on < 0) return;
    if (items[on].disabled) return sound("error");
    pick(items[on]);
  }
  function pointer(/** @type {number} */ x, /** @type {number} */ y) {
    const box = element.getBoundingClientRect();
    const [dx, dy] = [x - box.left - box.width / 2, y - box.top - box.height / 2];
    if (Math.hypot(dx, dy) < (box.width / 2) * (INNER / R)) point(-1);
    else point(Math.round(((Math.atan2(dx, -dy) + Math.PI * 2) % (Math.PI * 2)) / share) % items.length);
  }
  point(-1);
  title.textContent = middle.title;
  text.textContent = middle.text;

  return {
    element,
    choose,
    get on() { return on; },
    /** @param {number} degrees clockwise from the top */
    angle(degrees) { point(Math.round(degrees / (360 / items.length)) % items.length); },
    /** @param {number} x @param {number} y a point on the screen */
    pointer,
    /** @param {1 | -1} by */
    step(by) { point(on < 0 ? 0 : (on + by + items.length) % items.length); },
    /** @param {number} index */
    set(index) { if (items[index]) point(index); },
  };
}

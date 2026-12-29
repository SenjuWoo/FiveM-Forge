// The city on a page: drag, wheel, keys and controller, with pins at places of the game.
// @ts-check
import { h, icon, svg } from "./dom.js";
import { LAKES, LAND, NAMES, RIVERS, ROADS } from "./coast.js";

/** @typedef {{ id: number | string, x: number, y: number, label: string, icon: string, colour?: string }} Pin */

// What web/map.webp shows, in metres of the game: the six tiles of the pause menu. Change it together with the picture.
const WEST = -4140;
const NORTH = 8400;
const WIDE = 9000;
const HIGH = 13500;

/** The coast drawn from numbers, for as long as there is no picture. */
function drawing() {
  const line = (/** @type {number[][]} */ points, end = "") => `M${points.map(([x, y]) => `${x - WEST} ${NORTH - y}`).join("L")}${end}`;
  return svg("svg", { class: "k-map-picture", viewBox: `0 0 ${WIDE} ${HIGH}`, "aria-hidden": "true" },
    LAND.map((shape) => svg("path", { class: "k-map-land", d: line(shape, "Z") })),
    RIVERS.map((river) => svg("path", { class: "k-map-river", d: line(river) })),
    LAKES.map((shape) => svg("path", { class: "k-map-lake", d: line(shape, "Z") })),
    ROADS.map((road) => svg("path", { class: "k-map-road", d: line(road) })),
    NAMES.map(([name, x, y, size]) => svg("text", { class: "k-map-name", x: x - WEST, y: NORTH - y, "font-size": size }, name)));
}

/**
 * @param {{ pins: Pin[], pick: (pin: Pin) => void, spot?: (x: number, y: number) => void, picture?: string, words: { in: string, out: string, me: string } }} what
 *   spot: a double click on the map, in metres of the game; picture: a file in web/, without it the coast is drawn
 */
export function cityMap({ pins, pick, spot, picture, words }) {
  let scale = 0; // pixels for a metre
  let left = 0; // where the west and the north edge of the map lie, in pixels of the frame
  let top = 0;
  /** @type {any} */
  let me = null;
  /** @type {Map<string, HTMLElement>} */
  const shown = new Map();

  const plane = h("div.k-map-plane", null, drawing());
  const layer = h("div.k-map-pins");
  const here = h("div.k-map-me", { role: "img", "aria-label": words.me, hidden: true }, h("i"));
  const button = (/** @type {string} */ name, /** @type {string} */ label, /** @type {() => void} */ go) => h("button.k-btn.is-icon", { type: "button", "aria-label": label, title: label, onclick: go }, icon(name));
  const element = h("div.k-map", null, plane, layer,
    h("div.k-map-tools", null, button("plus", words.in, () => zoom(1.5)), button("minus", words.out, () => zoom(1 / 1.5)), button("current-location", words.me, () => me && look(me.x, me.y))));
  layer.append(here);

  if (picture) plane.replaceChildren(h("img.k-map-picture", { src: picture, alt: "", draggable: "false" }));

  const box = () => ({ w: element.clientWidth, h: element.clientHeight });
  const least = () => Math.max(box().w / WIDE, box().h / HIGH); // the map always fills its frame
  /** @param {{ x: number, y: number }} p */
  const pixel = (p) => [left + (p.x - WEST) * scale, top + (NORTH - p.y) * scale];

  function draw() {
    const { w, h: high } = box();
    if (!w) return;
    scale = Math.min(0.9, Math.max(least(), scale || least()));
    left = Math.min(0, Math.max(w - WIDE * scale, left));
    top = Math.min(0, Math.max(high - HIGH * scale, top));
    plane.style.transform = `translate(${left}px, ${top}px) scale(${scale})`;
    for (const pin of pins) {
      const [x, y] = pixel(pin);
      const mark = shown.get(String(pin.id));
      if (mark) mark.style.transform = `translate(${x}px, ${y}px) translate(-50%, -100%)`;
    }
    here.hidden = !me;
    if (me) {
      const [x, y] = pixel(me);
      here.style.transform = `translate(${x}px, ${y}px) rotate(${-me.heading}deg)`;
    }
    element.classList.toggle("is-near", scale > 0.12);
  }

  /** Zooms around a point of the frame, the middle without one. */
  function zoom(/** @type {number} */ by, x = box().w / 2, y = box().h / 2) {
    const before = scale;
    scale = Math.min(0.9, Math.max(least(), scale * by));
    left = x - ((x - left) * scale) / before;
    top = y - ((y - top) * scale) / before;
    draw();
  }
  function look(/** @type {number} */ x, /** @type {number} */ y, near = 0.22) {
    scale = Math.max(scale, near);
    left = box().w / 2 - (x - WEST) * scale;
    top = box().h / 2 - (NORTH - y) * scale;
    draw();
  }

  layer.append(...pins.map((pin) => {
    const mark = h("button.k-pin", { type: "button", data: { pin: pin.id }, "aria-label": pin.label, style: { "--c": pin.colour }, onclick: () => pick(pin),
      onfocus: () => {
        const [x, y] = pixel(pin);
        const { w, h: high } = box();
        if (x < 40 || y < 60 || x > w - 40 || y > high - 20) look(pin.x, pin.y, scale);
      } }, h("span.k-pin-head", null, icon(pin.icon)), h("span.k-pin-name", null, pin.label));
    shown.set(String(pin.id), mark);
    return mark;
  }));

  /** @type {{ x: number, y: number } | null} */
  let held = null;
  element.addEventListener("pointerdown", (/** @type {PointerEvent} */ e) => {
    if (/** @type {Element} */ (e.target).closest("button")) return;
    held = { x: e.clientX - left, y: e.clientY - top };
    element.setPointerCapture(e.pointerId);
    element.classList.add("is-held");
  });
  element.addEventListener("pointermove", (/** @type {PointerEvent} */ e) => {
    if (!held) return;
    left = e.clientX - held.x;
    top = e.clientY - held.y;
    draw();
  });
  element.addEventListener("pointerup", () => { held = null; element.classList.remove("is-held"); });
  element.addEventListener("wheel", (/** @type {WheelEvent} */ e) => {
    e.preventDefault();
    const r = element.getBoundingClientRect();
    zoom(Math.exp(-e.deltaY / 400), e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  element.addEventListener("dblclick", (/** @type {MouseEvent} */ e) => {
    if (!spot || /** @type {Element} */ (e.target).closest("button")) return;
    const r = element.getBoundingClientRect();
    spot((e.clientX - r.left - left) / scale + WEST, NORTH - (e.clientY - r.top - top) / scale);
  });
  const watch = new ResizeObserver(draw);
  watch.observe(element);

  return {
    element,
    look,
    zoom,
    /** Which pins are on the map. @param {(pin: Pin) => boolean} test */
    filter(test) { for (const pin of pins) /** @type {HTMLElement} */ (shown.get(String(pin.id))).hidden = !test(pin); },
    /** @param {string | number | null} id */
    choose(id) { shown.forEach((mark, key) => mark.classList.toggle("is-on", key === String(id))); },
    /** @param {{ x: number, y: number, heading: number } | null} place */
    me(place) { me = place; draw(); },
    end() { watch.disconnect(); },
  };
}

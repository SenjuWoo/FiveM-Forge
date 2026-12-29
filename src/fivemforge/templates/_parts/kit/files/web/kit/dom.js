// @ts-check
import { ICONS } from "./icons.js";

/**
 * Builds an element. Text always becomes a text node, so a player's name can never be read as HTML.
 * @param {string} tag "button.k-btn.is-go"
 * @param {Record<string, any> | null} [props] attributes; `onclick` and friends take functions, `data` and `style` an object
 * @param {...(Node | string | number | null | undefined | false | (Node | string | number | null | undefined | false)[])} children
 * @returns {any}
 */
export function h(tag, props, ...children) {
  const [name, ...classes] = tag.split(".");
  const element = document.createElement(name);
  element.classList.add(...classes.filter(Boolean));
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else if (key === "data") Object.assign(element.dataset, value);
    else if (key === "style") for (const [rule, set] of Object.entries(value)) set != null && element.style.setProperty(rule, String(set));
    else if (key === "value" || key === "checked") /** @type {any} */ (element)[key] = value;
    else element.setAttribute(key, value === true ? "" : String(value));
  }
  element.append(...children.flat().filter((c) => c != null && c !== false).map((c) => (c instanceof Node ? c : String(c))));
  return element;
}

const SVG = "http://www.w3.org/2000/svg";

/** An element of a drawing: svg("path", { d: "M0 0h9" }).
 * @param {string} tag
 * @param {Record<string, any>} [props]
 * @param {...any} children
 * @returns {any} */
export function svg(tag, props, ...children) {
  const element = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(props ?? {})) if (value != null && value !== false) element.setAttribute(key, String(value));
  element.append(...children.flat().filter((c) => c != null && c !== false));
  return element;
}

/** A line icon. The names are in icons.js; `fivemforge ui icons <word>` finds more.
 * @param {string} name
 * @param {string} [label] what it says, when no text stands beside it */
export function icon(name, label) {
  if (!ICONS[name]) console.warn(`no icon "${name}" in kit/icons.js: fivemforge ui icons add ${name} --into <this resource>`);
  return svg("svg", { class: "k-icon", viewBox: "0 0 24 24", ...(label ? { role: "img", "aria-label": label } : { "aria-hidden": "true" }) },
    svg("path", { d: ICONS[name] ?? "M4 4h16v16h-16z M4 4l16 16 M20 4l-16 16" }));
}

/** The line of key hints at the bottom of a window.
 * @param {...[string, string]} pairs */
export const keys = (...pairs) => h("div.k-keys", { "aria-hidden": "true" }, pairs.map(([key, text]) => h("span", null, h("kbd.k-kbd", null, key), text)));

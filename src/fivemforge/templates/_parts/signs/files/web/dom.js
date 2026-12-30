// @ts-check
import { ICONS } from "./icons.js";

/**
 * Builds an element. Text always becomes a text node, so a player's name can never be read as HTML.
 * @param {string} tag "button.btn.go"
 * @param {Record<string, any> | null} [props] attributes; `onclick` and friends take functions, `data` an object
 * @param {...(Node | string | number | null | undefined | false | (Node | string | false)[])} children
 * @returns {any}
 */
export function h(tag, props, ...children) {
  const [name, ...classes] = tag.split(".");
  const element = document.createElement(name);
  element.classList.add(...classes);
  for (const [key, value] of Object.entries(props ?? {})) {
    if (value == null || value === false) continue;
    if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else if (key === "data") Object.assign(element.dataset, value);
    else if (key === "value" || key === "checked") /** @type {any} */ (element)[key] = value;
    else element.setAttribute(key, value === true ? "" : String(value));
  }
  element.append(...children.flat().filter((c) => c != null && c !== false).map((c) => (c instanceof Node ? c : String(c))));
  return element;
}

const SVG = "http://www.w3.org/2000/svg";

/** @param {keyof typeof ICONS} name */
export function icon(name) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(SVG, "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}

/** The line of key hints at the bottom of a window.
 * @param {...[string, string]} pairs */
export const keys = (...pairs) => h("p.keys", { "aria-hidden": "true" }, pairs.map(([key, text]) => h("span", null, h("kbd", null, key), " ", text)));

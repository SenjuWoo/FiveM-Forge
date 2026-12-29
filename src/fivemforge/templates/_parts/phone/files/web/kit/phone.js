// An app for a phone. Inside a real phone it fills the screen the phone gives it; alone it brings a phone body of its own.
// @ts-check
import { h, icon } from "./dom.js";
import { listen, post, t } from "./nui.js";

/** A phone shows an app as a page inside its own page. */
export const inside = window.parent !== window.top;

const root = document.documentElement;
root.classList.toggle("inside", inside);

/** The frame of the app. Gives back the element for its views.
 * @param {HTMLElement} app
 * @returns {HTMLElement} */
export function body(app) {
  const screen = h("div.k-app");
  if (inside) app.append(screen);
  else {
    const clock = h("span");
    const tell = () => { clock.textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); };
    tell();
    setInterval(tell, 10_000);
    app.append(h("div.k-phone", null, h("div.k-status", { "aria-hidden": "true" }, clock, h("i"), h("span", null, icon("wifi"), icon("battery-3"))), screen));
  }
  return screen;
}

/** The bar on top of a view. @param {string} title @param {{ back?: () => void, act?: Node, small?: boolean }} [more] */
export const bar = (title, { back, act, small } = {}) => h(small || back ? "header.k-bar-top.is-small" : "header.k-bar-top", null,
  back && h("button.k-x", { type: "button", "aria-label": t("back"), data: { act: "back" }, onclick: back }, icon("chevron-left")), h("h1", null, title), act);

/** The views at the bottom. @param {{ id: string, label: string, icon: string, count?: number }[]} tabs @param {string} on @param {(id: string) => void} go */
export const tabs = (tabs, on, go) => h("nav.k-dockbar", null, tabs.map((tab) => h("button", { type: "button", "aria-current": tab.id === on && "page", data: { tab: tab.id }, onclick: () => go(tab.id) },
  h("span", null, icon(tab.icon), Boolean(tab.count) && h("b.k-dot", null, tab.count)), tab.label)));

if (inside) {
  window.addEventListener("pagehide", () => { post("left"); });
  // Some phones have to be told that somebody types, or the letters also drive the car.
  const typing = (/** @type {FocusEvent} */ e, /** @type {boolean} */ on) => /** @type {Element} */ (e.target).matches?.("input:not([type=checkbox], [type=range]), textarea") && post("typing", { on });
  document.addEventListener("focusin", (e) => typing(e, true));
  document.addEventListener("focusout", (e) => typing(e, false));
}

// For phones that have no call of their own to reach an app: the page of this resource hears the script and passes it on.
if ("BroadcastChannel" in window) {
  const channel = new BroadcastChannel("app");
  if (inside) channel.onmessage = ({ data }) => window.postMessage(data, "*");
  else listen({ inside(message) { channel.postMessage(message); } });
}

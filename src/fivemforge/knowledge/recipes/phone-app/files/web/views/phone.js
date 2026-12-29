// The app without a phone: the same page in a frame of its own.
import { h, icon } from "../dom.js";
import { post, t } from "../nui.js";
import { draw } from "../phone/app.js";

/** @param {HTMLElement} root */
export function open(root) {
  const screen = h("div.phone-app");
  root.append(h("div.stage", null, h("main.handheld", { role: "dialog", "aria-modal": "true" },
    screen, h("button.icon-btn.shut", { type: "button", "aria-label": t("phone_close"), onclick: () => post("close") }, icon("close")))));
  return { close: draw(screen, post) };
}

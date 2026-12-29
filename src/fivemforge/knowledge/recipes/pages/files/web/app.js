// The one page of this resource. A module shows web/views/<name>.js in it:
//   Page.show({ view = 'name', data = ... })               over the game, with the mouse
//   Page.send('update', data)                              changes what is shown
//   Page.send('overlay', { view = 'name', data = ... })    on the screen while the player plays; without data it goes away
import { focusFirst, listen, start } from "./nui.js";

const root = /** @type {HTMLElement} */ (document.getElementById("view"));
const overlays = /** @type {HTMLElement} */ (document.getElementById("overlay"));

/** @typedef {{ update?(data: any): void, close?(): void }} View */
/** @type {View | null} */
let shown = null;
/** Counts openings, so that a view whose file arrives late does not appear over a newer one. */
let turn = 0;
/** @type {Map<string, { element: HTMLElement, view: View }>} */
const running = new Map();

const NAME = /^[a-z][a-z0-9-]*$/;

/** @param {string} name */
async function load(name) {
  if (!NAME.test(name)) throw new Error(`no view ${name}`);
  if (!document.querySelector(`link[data-view="${name}"]`)) {
    const link = Object.assign(document.createElement("link"), { rel: "stylesheet", href: `views/${name}.css` });
    link.dataset.view = name;
    document.head.append(link);
    await new Promise((done) => ((link.onload = done), (link.onerror = done))); // a view without a style of its own is fine
  }
  return import(`./views/${name}.js`);
}

function clear() {
  shown?.close?.();
  shown = null;
  root.replaceChildren();
}

listen({
  async open({ view, data }) {
    const mine = ++turn;
    clear();
    const file = await load(view);
    if (mine !== turn) return;
    shown = file.open(root, data ?? {}) ?? {};
    focusFirst();
  },
  update: (data) => shown?.update?.(data),
  close() {
    turn++;
    clear();
  },
  async overlay({ view, data }) {
    const old = running.get(view);
    if (old && data) return old.view.update?.(data);
    if (old) {
      old.view.close?.();
      old.element.remove();
      running.delete(view);
    }
    if (!data || old) return;
    const element = document.createElement("div");
    const entry = { element, view: /** @type {View} */ ({}) };
    running.set(view, entry);
    const file = await load(view);
    if (running.get(view) !== entry) return;
    overlays.append(element);
    entry.view = file.open(element, data) ?? {};
  },
});

start();

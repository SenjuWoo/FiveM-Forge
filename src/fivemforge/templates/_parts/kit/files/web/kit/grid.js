// Slots with things in them that can be moved: with the mouse by dragging, with keys and controller by picking up and putting down.
// @ts-check
import { h } from "./dom.js";
import { number, onBack, t } from "./nui.js";
import { art, bar } from "./parts.js";
import { sound } from "./sound.js";

/** @typedef {{ slot: number, name: string, label: string, count: number, icon?: string, image?: string, hue?: string, wear?: number }} Thing */
/** @typedef {{ bag: string, slot: number }} Place */

/**
 * @param {{ move: (from: Place, to: Place, count: number) => void, pick: (place: Place, thing: Thing | null) => void, quick: (from: Place, count: number) => void }} calls
 *   move: the player wants a thing over there; pick: the focus is on this slot; quick: Shift + click, to the other bag.
 *   Call it once for the page. `hotkeys` of what it gives back: so many slots of the bag "me" show their number.
 */
export function grids({ move, pick, quick }) {
  /** @type {Map<string, { element: any, size: number, things: Map<number, Thing> }>} */
  const bags = new Map();
  /** @type {(Place & { ghost?: HTMLElement }) | null} */
  let held = null;
  /** @type {{ x: number, y: number, place: Place, button: number } | null} */
  let pressed = null;
  let dragged = false; // the click that ends a drag is no click

  const thing = (/** @type {Place} */ p) => bags.get(p.bag)?.things.get(p.slot) ?? null;
  const slotAt = (/** @type {number} */ x, /** @type {number} */ y) => /** @type {HTMLElement | null} */ (document.elementFromPoint(x, y)?.closest(".k-slot"));
  const place = (/** @type {HTMLElement} */ e) => ({ bag: /** @type {string} */ (e.dataset.bag), slot: Number(e.dataset.slot) });
  /** Ctrl takes one, the right button half of them. */
  const amount = (/** @type {Thing} */ it, /** @type {{ ctrlKey?: boolean, half?: boolean }} */ e) => (e.ctrlKey ? 1 : e.half ? Math.ceil(it.count / 2) : it.count);

  function draw(/** @type {string} */ id) {
    const bag = /** @type {any} */ (bags.get(id));
    const focused = bag.element.contains(document.activeElement) ? /** @type {any} */ (document.activeElement).dataset.slot : null;
    bag.element.replaceChildren(...Array.from({ length: bag.size }, (_, i) => {
      const slot = i + 1;
      const it = bag.things.get(slot);
      const hot = id === "me" && slot <= api.hotkeys;
      const mine = held?.bag === id && held.slot === slot;
      return h(`button.k-slot${mine ? ".is-held" : ""}`, { type: "button", data: { bag: id, slot, quiet: "" }, "aria-label": it ? `${it.label}, ${number(it.count)}` : t("slot", slot),
        onfocus: () => pick({ bag: id, slot }, it ?? null) },
        it && art({ ...it, name: it.name }), it && it.count > 1 && h("b", null, number(it.count)), hot && h("kbd", null, slot), it && h("em", null, it.label),
        it?.wear != null && bar(it.wear, it.wear < 25 ? "var(--bad)" : "var(--good)"));
    }));
    if (focused) bag.element.querySelector(`[data-slot="${focused}"]`)?.focus();
  }

  function let_go() {
    held?.ghost?.remove();
    const id = held?.bag;
    held = null;
    if (id && bags.has(id)) draw(id);
    document.querySelectorAll(".k-slot.is-target").forEach((e) => e.classList.remove("is-target"));
  }

  function put(/** @type {Place} */ to, /** @type {number} */ count) {
    const from = held;
    if (!from) return;
    let_go();
    if (from.bag === to.bag && from.slot === to.slot) return;
    sound("tick");
    move({ bag: from.bag, slot: from.slot }, to, count);
  }

  document.addEventListener("pointerdown", (e) => {
    const slot = /** @type {Element} */ (e.target).closest?.(".k-slot");
    dragged = false;
    if (!slot || !bags.has(/** @type {any} */ (slot).dataset.bag)) return;
    const from = place(/** @type {HTMLElement} */ (slot));
    if (thing(from)) pressed = { x: e.clientX, y: e.clientY, place: from, button: e.button };
  });
  document.addEventListener("pointermove", (e) => {
    if (pressed && !held && Math.hypot(e.clientX - pressed.x, e.clientY - pressed.y) > 6) {
      const it = /** @type {Thing} */ (thing(pressed.place));
      const ghost = h("div.k-ghost", null, h("div.k-slot", null, art({ ...it, name: it.name }), h("b", null, number(amount(it, { ctrlKey: e.ctrlKey, half: pressed.button === 2 })))));
      document.body.append(ghost);
      held = { ...pressed.place, ghost };
      draw(held.bag);
    }
    if (!held?.ghost) return;
    held.ghost.style.transform = `translate(calc(${e.clientX}px - 50%), calc(${e.clientY}px - 50%))`;
    const over = slotAt(e.clientX, e.clientY);
    document.querySelectorAll(".k-slot.is-target").forEach((s) => s !== over && s.classList.remove("is-target"));
    over?.classList.add("is-target");
  });
  document.addEventListener("pointerup", (e) => {
    const was = pressed;
    pressed = null;
    if (!held?.ghost || !was) return;
    dragged = true;
    const over = slotAt(e.clientX, e.clientY);
    const it = thing(was.place);
    if (over && it) put(place(over), amount(it, { ctrlKey: e.ctrlKey, half: was.button === 2 }));
    else let_go();
  });
  document.addEventListener("contextmenu", (e) => e.preventDefault());
  document.addEventListener("click", (e) => {
    const slot = /** @type {HTMLElement | null} */ (/** @type {Element} */ (e.target).closest?.(".k-slot"));
    if (!slot?.dataset.bag || dragged) return;
    const here = place(slot);
    const it = thing(here);
    if (held) return put(here, thing(held)?.count ?? 0);
    if (it && e.shiftKey) return quick(here, it.count);
    // Enter, Space and the controller press the button without a pointer: then it picks up.
    if (it && e.detail === 0) {
      held = here;
      sound("tick");
      draw(here.bag);
    } else slot.focus();
  });
  onBack(() => {
    if (!held) return false;
    let_go();
    return true;
  });

  const api = {
    hotkeys: 0,
    /** @param {string} id @param {number} size @param {Thing[]} list */
    bag(id, size, list) {
      const known = bags.get(id);
      const element = known?.element ?? h("div.k-slots");
      bags.set(id, { element, size, things: new Map(list.map((it) => [it.slot, it])) });
      if (held?.bag === id && !bags.get(id)?.things.has(held.slot)) let_go();
      draw(id);
      return element;
    },
    /** @param {string} id */
    forget(id) { bags.delete(id); },
    /** @param {Place} p */
    thing,
    clear() { let_go(); bags.clear(); },
  };
  return api;
}

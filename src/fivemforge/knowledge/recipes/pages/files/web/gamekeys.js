// Keys and controller for a game in a view: the arrows move the game and not the focus.

/** @type {Record<string, string>} */
const PAD = { left: "ArrowLeft", right: "ArrowRight", up: "ArrowUp", down: "ArrowDown", accept: "Enter" };

/**
 * As long as nobody calls onKey, the arrows move the focus from button to button as everywhere else.
 * @param {HTMLElement} element the window of the game
 * @param {AbortSignal} signal ends it
 */
export function gameKeys(element, signal) {
  /** @type {((key: string) => void)[]} */
  const heard = [];
  /** @type {Set<string>} keys that are down now */
  const held = new Set();
  /** @param {string} key */
  const tell = (key) => heard.forEach((fn) => fn(key));
  element.addEventListener("keydown", (event) => {
    held.add(event.key);
    if (!heard.length || event.key === "Escape" || event.key === "Tab") return;
    event.preventDefault();
    event.stopPropagation();
    if (!event.repeat) tell(event.key);
  }, { signal });
  element.addEventListener("keyup", (event) => held.delete(event.key), { signal });
  element.addEventListener("pad", (event) => {
    if (!heard.length) return;
    event.preventDefault();
    tell(PAD[/** @type {CustomEvent} */ (event).detail]);
  }, { signal });
  return { held, tell, onKey: (/** @type {(key: string) => void} */ fn) => heard.push(fn) };
}

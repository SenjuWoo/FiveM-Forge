// Shows what the server sent: tabs, rows, buttons. It decides nothing; every press goes to the server.
import { h, icon, keys } from "../dom.js";
import { onStep, post, t } from "../nui.js";

const MANY = 10; // from this many rows on there is a search field

/** @typedef {{ id?: string | number, title?: string, text?: string, plate?: string, bar?: number, button?: string | false, off?: string, tone?: string,
 *   ask?: { max: number, min?: number, value?: any, text?: boolean, label?: string } }} Row */
/** @typedef {{ title: string, text?: string, tabs?: { id: string, label: string }[], tab?: string, rows: Row[], empty?: string }} Data */

/** @param {HTMLElement} root @param {Data} first */
export function open(root, first) {
  let data = first;
  let search = "";
  const heading = h("h1");
  const text = h("p.hint");
  const tabs = h("nav.tabs");
  const field = h("input.input", { type: "search", placeholder: t("menu_search"), "aria-label": t("menu_search"), oninput: () => ((search = field.value.toLowerCase()), list()) });
  const rows = h("div.rows.scroll");
  root.append(h("div.stage", null, h("main.window.menu", { role: "dialog", "aria-modal": "true" },
    h("header.sign.head", null, heading, h("button.icon-btn", { type: "button", "aria-label": t("menu_close"), onclick: () => post("close") }, icon("close"))),
    h("div.body", null, text, tabs, field, rows),
    h("footer.foot", null, keys(["↑ ↓", t("menu_choose")], ["Esc", t("menu_close")])))));

  /** @param {Row} row @param {any} [value] */
  const pick = (row, value) => post("menuPick", { id: row.id, value });

  /** @param {Row} row */
  function draw(row) {
    const key = { key: String(row.id) };
    const label = row.button || t("menu_choose");
    if (!row.title) return h("button.btn.wide", { type: "button", data: key, disabled: !!row.off, class: `btn wide ${row.tone ?? ""}`, onclick: () => pick(row) }, label);

    /** @type {HTMLInputElement | null} */
    let asked = null;
    if (row.ask && !row.off) {
      const { max, min, value, text: words, label: name } = row.ask;
      asked = h("input.input", words
        ? { type: "text", maxlength: max, value: value ?? "", placeholder: name ?? "", "aria-label": name ?? row.title }
        : { type: "number", min: min ?? 1, max, value: value ?? min ?? 1, "aria-label": name ?? row.title });
      asked?.classList.add(words ? "words" : "count");
      asked?.addEventListener("keydown", (event) => event.key === "Enter" && send());
    }
    const send = () => pick(row, asked ? (row.ask?.text ? asked.value : Math.trunc(Number(asked.value))) : undefined);
    return h("div.row", { class: row.off ? "row off" : "row" },
      h("div.grow", null, h("h3", null, row.title), row.text && h("p", null, row.text), row.off && h("p.why", null, row.off),
        row.bar != null && h("div.bar", null, h("i", { style: `transform: scaleX(${Math.min(1, Math.max(0, row.bar))})` }))),
      row.plate && h("span.plate", null, row.plate),
      asked,
      row.button !== false && row.id != null && h("button", { type: "button", class: `btn ${row.tone ?? "go"}`, data: key, disabled: !!row.off, "aria-label": `${label}: ${row.title}`, onclick: send }, label));
  }

  function list() {
    const found = data.rows.filter((row) => `${row.title ?? row.button} ${row.text ?? ""}`.toLowerCase().includes(search));
    rows.replaceChildren(...(found.length ? found.map(draw) : [h("div.empty", null, data.empty ?? t("menu_nothing"))]));
  }

  function show() {
    const kept = /** @type {HTMLElement | null} */ (document.activeElement)?.dataset?.key;
    heading.textContent = data.title;
    text.textContent = data.text ?? "";
    text.hidden = !data.text;
    tabs.hidden = !data.tabs;
    tabs.replaceChildren(...(data.tabs ?? []).map(({ id, label }) =>
      h("button.tab", { type: "button", data: { key: `tab-${id}` }, "aria-pressed": String(id === data.tab), onclick: () => post("menuPick", { id }) }, label)));
    field.hidden = data.rows.length < MANY;
    if (field.hidden) search = field.value = "";
    list();
    const same = kept && /** @type {HTMLElement | null} */ (root.querySelector(`[data-key="${CSS.escape(kept)}"]:not(:disabled)`));
    (same || /** @type {HTMLElement | null} */ (rows.querySelector("button:not(:disabled)")) || /** @type {HTMLElement | null} */ (root.querySelector("button")))?.focus();
  }

  const stop = onStep((step) => {
    const all = data.tabs ?? [];
    const next = all[all.findIndex(({ id }) => id === data.tab) + step];
    if (next) post("menuPick", { id: next.id });
  });
  show();
  return { update: (/** @type {Data} */ next) => ((data = next), show()), close: stop };
}

// Draws what the server answers, and sends every press back. Used by the page in a phone and by the frame without one.
// @ts-check
import { h } from "../dom.js";

const REFRESH_MS = 20_000;

/** @typedef {{ id?: string | number, title?: string, text?: string, plate?: string, bar?: number, button?: string | false, off?: string, tone?: string,
 *   ask?: { max: number, min?: number, value?: any, text?: boolean, label?: string } }} Row */
/** @typedef {{ page?: string, pages: { id: string, label: string }[], title: string, text?: string, tabs?: { id: string, label: string }[], tab?: string,
 *   rows: Row[], empty: string, choose: string, note?: string, good?: boolean }} Screen */

/** @param {HTMLElement} root @param {(name: string, data: unknown) => Promise<any>} post @returns {() => void} stops it */
export function draw(root, post) {
  /** @type {Screen | null} */
  let now = null;
  let busy = false;
  const heading = h("h1");
  const note = h("p.note", { role: "status" });
  const list = h("div.list");
  const top = h("nav.parts");
  const bar = h("nav.pages");
  root.append(h("header.top", null, heading, top), note, list, bar);

  /** @param {string} name @param {unknown} data */
  async function ask(name, data) {
    if (busy) return;
    busy = true;
    const answer = await post(name, data);
    busy = false;
    if (answer) show(answer);
  }

  /** @param {Row} row */
  function card(row) {
    /** @type {any} */
    let field = null;
    if (row.ask && !row.off) {
      const { max, min, value, text, label } = row.ask;
      field = text
        ? h("textarea.field", { rows: 2, maxlength: max, placeholder: label ?? "", "aria-label": label ?? row.title })
        : h("input.field", { type: "number", min: min ?? 1, max, value: value ?? min ?? 1, "aria-label": label ?? row.title });
      if (text && value) field.value = value;
    }
    const press = () => {
      const value = field ? (row.ask?.text ? field.value : Math.trunc(Number(field.value))) : undefined;
      if (field && row.ask?.text && field.value.trim().length < (row.ask.min ?? 1)) return field.focus();
      ask("phonePick", { id: row.id, value });
    };
    return h("article.card", null,
      h("div.line", null, row.title && h("h2", null, row.title), row.plate && h("span.plate", null, row.plate)),
      row.text && h("p", null, row.text),
      row.bar != null && h("div.bar", null, h("i", { style: `width: ${Math.min(1, Math.max(0, row.bar)) * 100}%` })),
      row.off && h("p.why", null, row.off),
      field,
      row.button !== false && row.id != null && h("button", { type: "button", class: `press ${row.tone ?? ""}`, data: { key: String(row.id) }, disabled: !!row.off, onclick: press }, row.button || now?.choose));
  }

  /** @param {Screen} next */
  function show(next) {
    now = next;
    heading.textContent = next.title;
    note.textContent = next.note ?? next.text ?? "";
    note.hidden = !note.textContent;
    note.className = next.note ? (next.good ? "note good" : "note bad") : "note";
    top.hidden = !next.tabs;
    top.replaceChildren(...(next.tabs ?? []).map(({ id, label }) =>
      h("button", { type: "button", "aria-pressed": String(id === next.tab), onclick: () => ask("phonePick", { id }) }, label)));
    list.replaceChildren(...(next.rows.length ? next.rows.map(card) : [h("p.empty", null, next.empty)]));
    bar.hidden = (next.pages ?? []).length < 2;
    bar.replaceChildren(...(next.pages ?? []).map(({ id, label }) =>
      h("button", { type: "button", data: { key: `page-${id}` }, "aria-pressed": String(id === next.page), onclick: () => ask("phone", { tab: id }) }, label)));
  }

  const timer = setInterval(() => {
    const typing = root.querySelector("textarea:focus, input:focus") || [...root.querySelectorAll("textarea")].some((field) => field.value);
    if (!document.hidden && !typing) ask("phone", { tab: now?.page });
  }, REFRESH_MS);
  ask("phone", {});
  return () => clearInterval(timer);
}

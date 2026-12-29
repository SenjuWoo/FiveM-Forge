import { h, icon } from "./dom.js";
import { focusFirst, listen, number, post, start, t } from "./nui.js";

const app = document.getElementById("app");
await start();

const answer = (value) => post("answer", { value });

/** What is wrong with a value, or "" */
function problem(field, value) {
  if (field.type === "switch" || field.type === "range") return "";
  if (value === "" || value == null) return field.required ? t("missing") : "";
  if (field.type === "number") {
    if (!Number.isFinite(value)) return t("not_a_number");
    if (field.min != null && value < field.min) return t("too_small", number(field.min));
    if (field.max != null && value > field.max) return t("too_big", number(field.max));
  } else if (field.type !== "select") {
    if (field.min != null && value.length < field.min) return t("too_short", field.min);
    if (field.max != null && value.length > field.max) return t("too_long", field.max);
  }
  return "";
}

/** One field: { element, read(), check() } */
function build(field, index) {
  const id = `field-${index}`;
  const first = index === 0 ? { first: "" } : {};
  const error = h("span.error", { id: `${id}-error`, role: "alert", hidden: true });
  const hint = field.hint && h("span.hint", { id: `${id}-hint` }, field.hint);
  const common = { id, data: first, "aria-describedby": `${id}-hint ${id}-error` };
  let input;
  let read = () => input.value.trim();
  let element;

  if (field.type === "switch") {
    input = h("input", { ...common, type: "checkbox", role: "switch", checked: field.value === true });
    read = () => input.checked;
    element = h("label.switch", null, h("span", null, field.label, hint && h("br"), hint), input);
  } else if (field.type === "range") {
    const shown = h("output");
    input = h("input.range", { ...common, type: "range", min: field.min ?? 0, max: field.max ?? 100, step: field.step ?? 1, oninput: () => (shown.textContent = number(input.valueAsNumber)) });
    input.value = field.value ?? field.min ?? 0;
    shown.textContent = number(input.valueAsNumber);
    read = () => input.valueAsNumber;
    element = h("label.field", null, h("span", null, field.label, shown), input, hint);
  } else {
    if (field.type === "select") {
      input = h("select.input", common, field.options.map((o) => h("option", { value: o.value, selected: o.value === field.value }, o.label)));
    } else if (field.type === "area") {
      input = h("textarea.input.scroll", { ...common, rows: 4, maxlength: field.max, value: field.value ?? "" });
    } else {
      const numeric = field.type === "number";
      input = h("input.input", { ...common, type: "text", inputmode: numeric && "decimal", maxlength: numeric ? 16 : field.max, value: field.value ?? "", autocomplete: "off", spellcheck: "false" });
      if (numeric) read = () => (input.value.trim() === "" ? null : Number(input.value.replace(",", ".")));
    }
    element = h("label.field", null, field.label, input, hint, error);
  }

  const check = () => {
    const text = problem(field, read());
    error.textContent = text;
    error.hidden = !text;
    input.setAttribute("aria-invalid", String(!!text));
    return text ? input : null;
  };
  input.addEventListener("input", () => error.hidden || check());
  return { name: field.name, element, read, check };
}

function form(data) {
  const fields = (data.fields ?? []).map(build);
  const submit = (event) => {
    event.preventDefault();
    const wrong = fields.map((f) => f.check()).filter(Boolean);
    if (wrong.length) return wrong[0].focus();
    answer(data.kind === "confirm" ? true : Object.fromEntries(fields.map((f) => [f.name, f.read()])));
  };
  const danger = data.tone === "danger";
  return h("form", { novalidate: true, onsubmit: submit },
    data.text && h("p.text", { id: "text" }, data.text),
    fields.length > 0 && h("div.fields.scroll", null, fields.map((f) => f.element)),
    h("div.actions", null,
      h("button.btn", { type: "button", data: danger ? { first: "" } : {}, onclick: () => post("close") }, data.no ?? t("no")), // the safe answer has the focus
      h(danger ? "button.btn.stop" : "button.btn.go", { type: "submit", data: danger || fields.length ? {} : { first: "" } }, data.yes ?? t("yes"))));
}

function choices(data) {
  return h("div.choices", null,
    data.text && h("p.text", { id: "text" }, data.text),
    h("ul.scroll", null, data.options.map((o) => h("li", null,
      h("button", { type: "button", disabled: o.disabled, onclick: () => answer(o.value) }, h("strong", null, o.label), o.text && h("small", null, o.text), icon("arrow"))))));
}

listen({
  open(data) {
    app.replaceChildren(h("main.window", { role: data.kind === "confirm" ? "alertdialog" : "dialog", "aria-modal": "true", "aria-labelledby": "title", "aria-describedby": data.text && "text", data: { tone: data.tone ?? "" } },
      h("header.sign", null, h("h1", { id: "title" }, data.title),
        h("button.icon-btn.close", { type: "button", "aria-label": t("close"), onclick: () => post("close") }, icon("close"))),
      data.kind === "choose" ? choices(data) : form(data)));
    app.hidden = false;
    const main = app.querySelector("[data-first]") ?? app.querySelector(".choices button:not(:disabled)");
    if (main) main.focus();
    else focusFirst();
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

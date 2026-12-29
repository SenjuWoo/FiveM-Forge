import { h, icon } from "./kit/dom.js";
import { focusFirst, listen, number, post, start, t } from "./kit/nui.js";
import { win } from "./kit/parts.js";
import { sound } from "./kit/sound.js";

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
  const error = h("span.k-error", { id: `${id}-error`, role: "alert", hidden: true });
  const hint = field.hint && h("span.k-hint", { id: `${id}-hint` }, field.hint);
  const common = { id, data: first, "aria-describedby": `${id}-hint ${id}-error` };
  let input;
  let read = () => input.value.trim();
  let element;

  if (field.type === "switch") {
    input = h("input", { ...common, type: "checkbox", role: "switch", checked: field.value === true });
    read = () => input.checked;
    element = h("label.k-switch", null, h("span", null, field.label, hint && h("br"), hint), input);
  } else if (field.type === "range") {
    const shown = h("output.k-num");
    input = h("input.k-range", { ...common, type: "range", min: field.min ?? 0, max: field.max ?? 100, step: field.step ?? 1, oninput: () => (shown.textContent = number(input.valueAsNumber)) });
    input.value = field.value ?? field.min ?? 0;
    shown.textContent = number(input.valueAsNumber);
    read = () => input.valueAsNumber;
    element = h("label.k-field", null, h("span", null, field.label, shown), input, hint);
  } else {
    if (field.type === "select") {
      input = h("select.k-input", common, field.options.map((o) => h("option", { value: o.value, selected: o.value === field.value }, o.label)));
    } else if (field.type === "area") {
      input = h("textarea.k-input", { ...common, rows: 4, maxlength: field.max, value: field.value ?? "" });
    } else {
      const numeric = field.type === "number";
      input = h("input.k-input", { ...common, type: "text", inputmode: numeric && "decimal", maxlength: numeric ? 16 : field.max, value: field.value ?? "", autocomplete: "off", spellcheck: "false" });
      if (numeric) read = () => (input.value.trim() === "" ? null : Number(input.value.replace(",", ".")));
    }
    element = h("label.k-field", null, h("span", null, field.label), input, hint, error);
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
  return h("form.k-body.k-stack", { novalidate: true, onsubmit: submit },
    data.text && h("p", { id: "text" }, data.text),
    fields.length > 0 && h("div.k-stack.k-scroll", null, fields.map((f) => f.element)),
    h("div.k-line.actions", null,
      h("button.k-btn", { type: "button", data: danger ? { first: "" } : {}, onclick: () => post("close") }, data.no ?? t("no")), // the safe answer has the focus
      h(danger ? "button.k-btn.is-stop" : "button.k-btn.is-go", { type: "submit", data: danger || fields.length ? {} : { first: "" } }, data.yes ?? t("yes"))));
}

function choices(data) {
  return h("div.k-body.k-stack.choices", null,
    data.text && h("p", { id: "text" }, data.text),
    h("div.k-list.k-scroll", null, data.options.map((o) =>
      h("button.k-row", { type: "button", disabled: o.disabled, title: o.disabled && (o.text ?? o.label), onclick: () => answer(o.value) },
        o.icon && h("span.k-badge", null, icon(o.icon)), h("span.is-grow", null, h("strong", null, o.label), o.text && h("small", null, o.text)), icon("chevron-right")))));
}

listen({
  open(data) {
    const danger = data.tone === "danger";
    app.replaceChildren(win({
      title: data.title, icon: data.icon ?? (danger ? "alert-triangle" : null), width: "32rem", role: data.kind === "confirm" ? "alertdialog" : "dialog", about: data.text && "text",
      body: data.kind === "choose" ? choices(data) : form(data),
    }));
    sound(danger ? "notify" : "open");
    app.hidden = false;
    const main = app.querySelector("[data-first]") ?? app.querySelector(".choices .k-row:not(:disabled)");
    if (main) main.focus();
    else focusFirst();
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

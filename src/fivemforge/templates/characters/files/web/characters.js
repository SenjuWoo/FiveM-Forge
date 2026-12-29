import { h, icon } from "./kit/dom.js";
import { back, focusFirst, listen, onBack, post, settings, start, t } from "./kit/nui.js";

const app = document.getElementById("app");
await start();

let data = {}; // what the client script sent with `open`
let selected = null;
let leave = null; // what Escape does in the current view

const problem = h("p.k-error", { role: "alert" });

/** Asks the client script. The page takes no second click while it waits; nothing comes back when it worked. */
async function ask(name, value) {
  problem.textContent = "";
  app.inert = true;
  const answer = await post(name, value);
  app.inert = false;
  if (answer && !answer.error) return;
  const { nameLength, birthYears } = data;
  const values = { error_bad_name: [nameLength?.Min, nameLength?.Max], error_bad_birth_date: [birthYears?.Min, birthYears?.Max] };
  const key = answer?.error ?? "error_other";
  problem.textContent = t(key, ...(values[key] ?? []));
}

function show(title, onLeave, ...children) {
  leave = onLeave;
  problem.textContent = "";
  app.replaceChildren(h("header.k-head", null, h("div.k-title", null, h("h1", null, t(title)))), ...children.filter(Boolean), problem);
  focusFirst();
}

const button = (kind, text, onclick, props = {}) => h(`button.k-btn${kind}`, { type: "button", onclick, ...props }, t(text));

// ---- the list --------------------------------------------------------------------------------------------------------

/** A date as the player writes it; a text that is no date stays as it is. */
function day(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(settings.language, { timeZone: "UTC" });
}

const about = (character) => [
  character.job,
  t("born", day(character.born)),
  character.lastPlayed ? t("last_played", day(character.lastPlayed * 1000)) : t("never_played"),
].filter(Boolean).join(" · ");

function choose() {
  const question = h("p.question");
  const actions = h("div.actions");

  const drawActions = () => {
    actions.replaceChildren(...(selected ? [
      button(".is-go", "play", () => ask("play", { id: selected.id }), { data: { first: "" } }),
      data.canDelete && button("", "delete", remove),
    ].filter(Boolean) : []));
  };
  const remove = () => {
    leave = drawAgain;
    actions.replaceChildren(
      button("", "keep", drawAgain, { data: { first: "" } }), // the safe answer has the focus
      button(".is-stop", "delete_yes", () => ask("delete", { id: selected.id })));
    question.textContent = t("delete_ask", selected.name);
    actions.firstElementChild.focus();
  };
  const drawAgain = () => {
    leave = null;
    question.textContent = problem.textContent = "";
    drawActions();
    actions.firstElementChild?.focus();
  };

  const people = data.characters.map((character) => {
    const card = h("button", { type: "button", "aria-pressed": String(character === selected), onclick() {
      if (character === selected) return;
      selected = character;
      for (const other of people) other.setAttribute("aria-pressed", String(other === card));
      post("preview", { id: character.id });
      drawAgain();
      card.focus();
    } }, h("strong", null, character.name), h("small", null, about(character)));
    return card;
  });
  drawActions();
  show("title", null,
    h("ul.people.k-scroll", null, people.map((card) => h("li", null, card)),
      data.slots > data.characters.length && h("li", null, h("button.new", { type: "button", onclick: create }, icon("plus"), t("new")))),
    question,
    actions,
    data.problem === "error_list" && h("div.actions", null, button(".is-go", "again", () => ask("reload"))));
  if (data.problem) problem.textContent = t(data.problem);
}

// ---- a new one -------------------------------------------------------------------------------------------------------

function create() {
  const { nameLength, birthYears } = data;
  const field = (name, props) => h("label.k-field", null, h("span", null, t(name)), h("input.k-input", { name, required: true, autocomplete: "off", spellcheck: "false", ...props }));
  const text = { type: "text", minlength: nameLength.Min, maxlength: nameLength.Max };
  const body = (gender, checked) => h("label", null, h("input", { type: "radio", name: "gender", value: gender, checked, onchange: () => post("preview", { gender }) }), h("span", null, t(gender)));

  const cancel = () => {
    post("preview", { id: selected?.id });
    choose();
  };
  show("title_new", cancel, h("form", { novalidate: true, onsubmit(event) {
    event.preventDefault();
    const value = Object.fromEntries(new FormData(event.target));
    ask("create", { firstName: value.first_name, lastName: value.last_name, birthDate: value.birth_date, nationality: value.nationality, gender: value.gender });
  } },
    field("first_name", { ...text, data: { first: "" } }),
    field("last_name", text),
    field("birth_date", { type: "date", min: `${birthYears.Min}-01-01`, max: `${birthYears.Max}-12-31` }),
    data.nationality && field("nationality", text),
    h("fieldset", null, h("legend", null, t("gender")), body("male", true), body("female", false)),
    h("div.actions", null, h("button.k-btn.is-go", { type: "submit" }, t("create")), button("", "cancel", back))));
  post("preview", { gender: "male" });
}

// ---- where to --------------------------------------------------------------------------------------------------------

function place() {
  show("title_place", null, h("ul.places.k-scroll", null, data.places.map(({ key, label }) =>
    h("li", null, h("button", { type: "button", onclick: () => ask("place", { key }) }, label ?? t("last_place"))))));
}

onBack(() => {
  leave?.();
  return true; // nobody leaves without a character
});

listen({
  open(message) {
    data = message;
    app.hidden = false;
    if (data.view === "place") return place();
    selected = data.characters.find((c) => c.id === selected?.id) ?? data.characters[0] ?? null;
    if (selected && selected !== data.characters[0]) post("preview", { id: selected.id });
    choose();
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

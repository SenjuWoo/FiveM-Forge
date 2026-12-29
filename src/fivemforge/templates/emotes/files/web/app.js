// Type to search, arrow keys to choose, Enter to play. The list is built once; the search only hides rows.
const $ = (id) => document.getElementById(id);
const menu = $("menu");
const search = $("search");
const list = $("list");
const rows = []; // { node, group, words }
let chosen = null;

// FiveM defines the function in the page itself, not in a page inside a page.
const resource = window.GetParentResourceName?.() ?? location.hostname.replace(/^cfx-nui-/, "");

async function post(name, body = {}) {
  const response = await fetch(`https://${resource}/${name}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return response.json();
}

function choose(row) {
  chosen?.node.setAttribute("aria-selected", "false");
  chosen = row ?? null;
  if (!chosen) {
    search.removeAttribute("aria-activedescendant");
    return;
  }
  chosen.node.setAttribute("aria-selected", "true");
  chosen.node.scrollIntoView({ block: "nearest" });
  search.setAttribute("aria-activedescendant", chosen.node.id);
}

const visible = () => rows.filter((row) => !row.node.hidden);

function filter() {
  const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
  for (const row of rows) row.node.hidden = !words.every((word) => row.words.includes(word));
  for (const group of list.querySelectorAll("section")) group.hidden = !group.querySelector("[role=option]:not([hidden])");
  $("nothing").hidden = visible().length > 0;
  choose(visible()[0]);
}

function addGroup(title, entries) {
  const section = document.createElement("section");
  const heading = document.createElement("h2");
    heading.className = "k-h3";
  heading.textContent = title;
  section.append(heading);
  for (const { action, id, label, hint } of entries) {
    const node = document.createElement("div");
    node.id = `row-${rows.length}`;
    node.role = "option";
    node.className = "k-row";
    node.dataset.action = action;
    node.dataset.id = id;
    const name = document.createElement("span");
    name.textContent = label;
    const command = document.createElement("kbd");
    command.textContent = hint;
    node.append(name, command);
    const row = { node, words: `${label} ${hint} ${title}`.toLowerCase() };
    node.addEventListener("click", () => post(action, { id }));
    node.addEventListener("mousemove", () => chosen !== row && choose(row));
    rows.push(row);
    section.append(node);
  }
  list.append(section);
}

search.addEventListener("input", filter);

window.addEventListener("keydown", (event) => {
  if (menu.hidden) return;
  if (event.key === "Escape") {
    post("close");
  } else if (event.key === "Enter" && chosen) {
    post(chosen.node.dataset.action, { id: chosen.node.dataset.id });
  } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    const all = visible();
    const step = event.key === "ArrowDown" ? 1 : -1;
    choose(all[(all.indexOf(chosen) + step + all.length) % all.length]);
  }
});

const actions = {
  open({ walk }) {
    for (const { node } of rows) {
      if (node.dataset.action === "walk") node.classList.toggle("active", node.dataset.id === walk);
    }
    menu.hidden = false;
    search.value = "";
    filter();
    search.focus();
  },
  close() {
    menu.hidden = true;
  },
};

window.addEventListener("message", ({ data }) => {
  if (Object.hasOwn(actions, data.action)) actions[data.action](data.data ?? {});
});

post("ready").then(({ emotes, walks, command, texts }) => {
  $("title").textContent = texts.title;
  search.placeholder = texts.search;
  search.setAttribute("aria-label", texts.search);
  for (const group of new Set(emotes.map((emote) => emote.group))) {
    const entries = emotes.filter((emote) => emote.group === group);
    addGroup(group, entries.map(({ id, label }) => ({ action: "play", id, label, hint: `${command} ${id}` })));
  }
  const styles = [{ id: "", label: texts.normal }, ...walks];
  addGroup(texts.walks, styles.map(({ id, label }) => ({ action: "walk", id, label, hint: `/walk ${id}`.trim() })));
  const nothing = document.createElement("p");
  nothing.id = "nothing";
  nothing.className = "k-empty";
  nothing.textContent = texts.nothing;
  nothing.hidden = true;
  list.append(nothing);
});

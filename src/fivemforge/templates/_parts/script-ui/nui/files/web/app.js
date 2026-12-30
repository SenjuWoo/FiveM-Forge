const $ = (id) => document.getElementById(id);
const panel = $("panel");
const message = $("message");
const useButton = $("use");
let texts = {};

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

function say(text, tone = "") {
  message.textContent = text; // textContent, never innerHTML: names can come from players
  message.className = tone ? `is-${tone}` : "k-muted";
}
//@if example=full

function progress(seconds) {
  $("progress").hidden = !seconds;
  $("bar").style.animation = seconds ? `fill ${seconds}s linear both` : "none";
}
//@end

const actions = {
  open({ title }) {
    $("title").textContent = title;
    say(texts.intro);
    useButton.disabled = false;
    panel.hidden = false;
    useButton.focus();
  },
  close() {
    panel.hidden = true;
//@if example=full
    progress(0);
//@end
  },
//@if example=full
  search({ seconds }) {
    say(texts.searching);
    progress(seconds);
  },
//@end
  result({ text, good }) {
    say(text, good ? "good" : "bad");
    useButton.disabled = good;
//@if example=full
    progress(0);
//@end
  },
};

window.addEventListener("message", ({ data }) => {
  if (Object.hasOwn(actions, data.action)) actions[data.action](data.data ?? {});
});

window.addEventListener("keydown", ({ key }) => {
  if (key === "Escape" && !panel.hidden) post("close");
});

useButton.addEventListener("click", () => {
  useButton.disabled = true;
  post("use");
});
$("close").addEventListener("click", () => post("close"));

post("ready").then((loaded) => {
  texts = loaded;
  useButton.textContent = texts.use;
  $("close").textContent = texts.close;
});

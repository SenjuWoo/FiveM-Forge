import { listen, onBack, post, start, t } from "./kit/nui.js";
import { sound } from "./kit/sound.js";
import { wheel } from "./kit/wheel.js";

const app = document.getElementById("app");
await start();

let path = []; // the wheels that are open, the last one on screen
let now = null;
let key = ""; // the key that is held; "" once it was let go
let opened = 0;

function draw() {
  const items = path.at(-1);
  now = wheel({
    items,
    middle: path.length > 1 ? { title: t("back"), text: t("back_hint"), back } : { title: t("choose"), text: t("choose_hint") },
    pick(item) {
      if (!item.items) return post("pick", { id: item.id });
      sound("click");
      path.push(item.items);
      draw();
    },
  });
  app.replaceChildren(now.element);
  now.element.querySelector("button").focus({ preventScroll: true });
}

function back() {
  if (path.length < 2) return false;
  path.pop();
  draw();
  return true;
}
onBack(back);

addEventListener("pointermove", (e) => {
  if (!app.hidden && (e.movementX || e.movementY)) now.pointer(e.clientX, e.clientY);
});
addEventListener("keydown", (e) => {
  if (app.hidden) return;
  if (/^[1-8]$/.test(e.key)) {
    now.set(Number(e.key) - 1);
    now.choose();
  } else if (e.key === "ArrowRight" || e.key === "ArrowDown") now.step(1);
  else if (e.key === "ArrowLeft" || e.key === "ArrowUp") now.step(-1);
  else return;
  e.preventDefault();
  e.stopImmediatePropagation();
}, true);
// Letting go of the key picks what the mouse points at. A short press keeps the wheel open.
addEventListener("keyup", (e) => {
  if (app.hidden || !key || e.key.toLowerCase() !== key.toLowerCase()) return;
  key = "";
  if (performance.now() - opened > 220 && now.on >= 0) now.choose();
});

listen({
  open(data) {
    path = [data.items];
    key = data.key ?? "";
    opened = performance.now();
    app.hidden = false;
    draw();
    sound("open");
  },
  point(degrees) {
    if (!app.hidden) now.angle(degrees);
  },
  pad(direction) { // the cross of the controller goes round; the bridge does accept and back
    if (!app.hidden && ["right", "down", "left", "up"].includes(direction)) now.step(direction === "right" || direction === "down" ? 1 : -1);
  },
  close() {
    app.hidden = true;
    app.replaceChildren();
  },
});

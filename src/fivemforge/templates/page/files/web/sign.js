// The page on a sign. Without `?screen=` it is the page of the resource, which stays empty in the game and shows itself to `fivemforge ui`.
import { h, icon } from "./kit/dom.js";
import { listen, post, start } from "./kit/nui.js";

const root = document.documentElement;
const app = document.getElementById("app");
const id = new URLSearchParams(location.search).get("screen");
let board;

/** The letters grow until the sign is full: a short text is read from across the street, a long one still fits. */
function fit() {
  if (!board) return;
  const over = (part) => part && (part.scrollHeight > part.clientHeight + 1 || part.scrollWidth > part.clientWidth + 1);
  const words = board.querySelector(".words");
  let low = 4;
  let high = Math.min(board.clientHeight, board.clientWidth) / (board.matches(".is-poster") ? 15 : 7); // a poster is its picture
  for (let i = 0; i < 9; i++) {
    const middle = (low + high) / 2;
    root.style.fontSize = `${middle}px`;
    if (over(board) || over(words)) high = middle;
    else low = middle;
  }
  root.style.fontSize = `${low}px`;
}

function show({ width, height, title, sub, icon: name, rows, text, image, note }) {
  if (!width) return;
  const tone = (word) => (["good", "bad", "warn"].includes(word) ? `.is-${word}` : "");
  board = h(`div.sign${image ? ".is-poster" : ""}`, { style: { "--shape": width / height } },
    image && h("img.picture", { src: image, alt: "" }),
    title && h("header.k-head", null, name && icon(name), h("div.k-title", null, h("h1", null, title), sub && h("p", null, sub))),
    !image && h("div.words", null,
      rows && h("ul", null, rows.map(([what, value, colour]) => h("li", null, h("span", null, what), h(`b.k-num${tone(colour)}`, null, value)))),
      text && h("p", null, text)),
    note && h("footer", null, note));
  app.replaceChildren(board);
  app.hidden = false;
  fit();
}

root.classList.toggle("in-world", Boolean(id));
listen({ show });
await start();
if (id) show((await post("sign", { id })) ?? {});
document.fonts.addEventListener("loadingdone", fit);
window.addEventListener("resize", fit);

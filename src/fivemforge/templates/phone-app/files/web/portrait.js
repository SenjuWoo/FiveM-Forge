// Draws a person out of six numbers. server/dating.lua knows how many of each there are.
import { svg } from "./kit/dom.js";

const SKIN = ["#f6d3bd", "#e9b48f", "#cf9168", "#a86b45", "#7d4a2e", "#55301f"];
const HAIR = ["#1d1512", "#4a2a18", "#8a5426", "#d2a254", "#b5431f", "#b9bcc4"];
const COAT = ["#e4e0d6", "#26334d", "#b8323e", "#2f7d5b", "#e0a92e", "#6a4aa8"];
const BACK = [["#ffb37a", "#e0567a"], ["#7fd3e8", "#3b6fd1"], ["#ffe08a", "#f08a3c"], ["#b7a2f2", "#5b3bb0"], ["#9be0a8", "#2a8f7a"], ["#f7b9cf", "#a13b7c"]];

/** What can be chosen: name of the part and how many there are. */
export const PARTS = { skin: 6, hair: 7, colour: 6, coat: 6, backdrop: 6, extra: 4 };

/** Behind the head, over the head. */
const STYLES = [
  () => [[], []],
  () => [[], ["M58 92c-4-40 22-56 44-56 26 0 46 18 40 56-4-14-8-24-14-30-18 6-40 4-54-2-8 6-14 16-16 32z"]],
  () => [["M52 96c-6-50 26-66 48-66s54 16 48 66l6 78c-30 14-78 14-108 0z"], ["M58 98c-2-38 20-54 42-54s44 14 42 54c-6-16-14-26-22-34-18 12-40 16-54 16-4 6-6 10-8 18z"]],
  () => [["M100 6a22 22 0 1 1 0 44 22 22 0 0 1 0-44z"], ["M58 92c-2-36 20-52 42-52s44 16 42 52c-6-18-20-30-42-30S64 74 58 92z"]],
  () => [["M100 24c40-6 66 26 58 62 10 20 4 48-14 54H56c-18-6-24-34-14-54-8-36 18-68 58-62z"], ["M58 96c-4-14-2-26 6-34 4-10 18-18 30-16 14-8 34 0 38 12 12 8 12 24 10 38-6-10-10-18-14-22-12 4-20 2-28-2-10 6-22 6-28 2-6 6-10 12-14 22z"]],
  () => [[], ["M86 66c-6-26 0-50 14-58 14 8 20 32 14 58-8-4-20-4-28 0z", "M60 88c0-12 4-22 10-28 2 10 0 20-4 32zM140 88c0-12-4-22-10-28-2 10 0 20 4 32z"]],
  () => [["M52 92c-4-46 24-62 48-62s52 16 48 62l-2 44H54z"], ["M58 100c-4-40 20-56 42-56s46 14 42 56l-8-24H66z"]],
];

/** @param {{ skin?: number, hair?: number, colour?: number, coat?: number, backdrop?: number, extra?: number }} look @param {string} name */
export function portrait(look, name) {
  const skin = SKIN[look.skin ?? 0];
  const hair = HAIR[look.colour ?? 0];
  const coat = COAT[look.coat ?? 0];
  const [from, to] = BACK[look.backdrop ?? 0];
  const [behind, over] = STYLES[look.hair ?? 0]();
  const extra = look.extra ?? 0; // 1 glasses, 2 beard, 3 both
  const id = `back${look.backdrop ?? 0}`;
  const path = (d, fill, more) => svg("path", { d, fill, ...more });
  return svg("svg", { class: "portrait", viewBox: "0 0 200 240", preserveAspectRatio: "xMidYMid slice", role: "img", "aria-label": name },
    svg("defs", null, svg("linearGradient", { id, x2: "0.6", y2: "1" }, svg("stop", { "stop-color": from }), svg("stop", { offset: "1", "stop-color": to }))),
    svg("rect", { width: 200, height: 240, fill: `url(#${id})` }),
    svg("circle", { cx: 150, cy: 54, r: 70, fill: "#fff", opacity: 0.14 }),
    behind.map((d) => path(d, hair)),
    path("M14 240c2-44 30-60 62-66h48c32 6 60 22 62 66z", coat),
    path("M76 174l24 34 24-34-10-6H86z", skin),
    path("M82 130h36v42c-6 14-30 14-36 0z", skin),
    path("M82 142c8 14 28 14 36 0v16c-8 10-28 10-36 0z", "#000", { opacity: 0.14 }),
    path("M60 90c0-32 18-48 40-48s40 16 40 48c0 34-20 60-40 60S60 124 60 90z", skin),
    svg("ellipse", { cx: 59, cy: 98, rx: 7, ry: 11, fill: skin }), svg("ellipse", { cx: 141, cy: 98, rx: 7, ry: 11, fill: skin }),
    extra > 1 && path("M62 104c4 34 22 50 38 50s34-16 38-50c-6 12-14 16-22 14-10-4-22-4-32 0-8 2-16-2-22-14z", hair, { opacity: 0.94 }),
    path("M70 82q10-7 21-2M109 80q11-5 21 2", "none", { stroke: hair, "stroke-width": 4.5, "stroke-linecap": "round" }),
    svg("ellipse", { cx: 81, cy: 95, rx: 5, ry: 6, fill: "#231815" }), svg("ellipse", { cx: 119, cy: 95, rx: 5, ry: 6, fill: "#231815" }),
    svg("circle", { cx: 83, cy: 93, r: 1.7, fill: "#fff" }), svg("circle", { cx: 121, cy: 93, r: 1.7, fill: "#fff" }),
    path("M100 97c-3 9-5 13-1 15h5", "none", { stroke: "#000", "stroke-width": 2.6, "stroke-linecap": "round", opacity: 0.3 }),
    path("M86 125q14 12 28 0q-14 5-28 0z", "#fff"), path("M85 124q15 15 30 0", "none", { stroke: "#7a2b2b", "stroke-width": 3, "stroke-linecap": "round" }),
    extra % 2 === 1 && svg("g", { fill: "#fff", "fill-opacity": 0.16, stroke: "#20242c", "stroke-width": 3.5 }, svg("rect", { x: 66, y: 84, width: 29, height: 24, rx: 9 }), svg("rect", { x: 105, y: 84, width: 29, height: 24, rx: 9 }), path("M95 93q5-4 10 0", "none")),
    over.map((d) => path(d, hair)));
}

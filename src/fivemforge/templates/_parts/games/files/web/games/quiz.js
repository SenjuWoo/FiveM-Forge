// Quiz: the server asks and keeps the clock, quick answers are worth more. The questions are in config/questions.lua.
import { t } from "../kit/nui.js";

const COLOURS = ["#e0484f", "#2f7fe0", "#d99a1c", "#2c9d62"];
const TOP = 268;
const HIGH = 66;

let view; // the question on screen
let result; // what the server said about the answer
let chosen; // the answer that is marked, or was given
let given;
let busy;
let left; // seconds
let shown; // seconds since the question came
let row; // right answers in a row

function reset(api) {
  view = result = null;
  chosen = given = -1;
  busy = true;
  left = shown = row = 0;
  api.ready = (first) => ask(first);
}

function ask(next) {
  busy = false;
  if (!next?.answers) return; // the server refused
  view = next;
  result = null;
  chosen = 0;
  given = -1;
  left = next.seconds;
  shown = 0;
}

function answer(i, api) {
  if (busy || given >= 0 || !view) return;
  busy = true;
  given = i;
  api.ask({ answer: i + 1 }).then((said) => {
    busy = false;
    if (!said || said.problem) return;
    result = said;
    shown = 0;
    const right = said.gained > 0;
    row = right ? row + 1 : 0;
    if (right) {
      api.score = said.score;
      api.float(180, TOP + (said.right - 1) * (HIGH + 10) + 20, `+${said.gained}`, "#ffffff", 32);
      api.burst(180, TOP + (said.right - 1) * (HIGH + 10) + 33, "#ffe07a", 24, 260);
      [520, 660, 780, 1040].forEach((tone, n) => api.sfx(tone * (1 + row * 0.04), tone * (1 + row * 0.04), 0.09, "triangle", 0.06, n * 0.06));
    } else {
      api.shake(8);
      api.sfx(220, 120, 0.35, "sawtooth", 0.05);
    }
  });
}

function update(dt, input, api) {
  if (!view) return;
  shown += dt;
  if (result) {
    if (shown < 1.6 || busy) return;
    busy = true;
    if (result.last) return api.over();
    return void api.ask({ act: "next" }).then(ask);
  }
  const before = Math.ceil(left);
  if (given < 0) left -= dt;
  if (left <= 5 && Math.ceil(left) !== before && left > 0) api.sfx(880, 880, 0.04, "sine", 0.05);
  if (left <= 0) return answer(-1, api);
  const many = view.answers.length;
  if (input.pressed.has("up")) chosen = (chosen + many - 1) % many;
  if (input.pressed.has("down")) chosen = (chosen + 1) % many;
  if (input.tap) {
    const i = Math.floor((input.tap.y - TOP) / (HIGH + 10));
    if (i >= 0 && i < many && input.tap.y - TOP - i * (HIGH + 10) < HIGH) answer(i, api);
  } else if (input.pressed.has("a") && !input.point) answer(chosen, api);
}

function draw(g, api) {
  const back = g.createLinearGradient(0, 0, 360, 600);
  back.addColorStop(0, "#3a1d6e");
  back.addColorStop(1, "#17113b");
  g.fillStyle = back;
  g.fillRect(-10, -10, 380, 620);
  g.fillStyle = "rgb(255 255 255 / 0.05)";
  for (let i = 0; i < 5; i++) { g.beginPath(); g.arc(300, 60, 60 + i * 60, 0, 7); g.fill(); }
  if (!view) return api.text(g, "...", 180, 300, 30, { align: "center" });

  api.text(g, t("question_of", view.number, view.of), 20, 30, 16, { colour: "#d9cff7", font: "body", weight: 600 });
  for (let i = 0; i < view.of; i++) {
    g.fillStyle = i < view.number - 1 || (i === view.number - 1 && result) ? "#ffe07a" : i === view.number - 1 ? "#ffffff" : "rgb(255 255 255 / 0.25)";
    g.beginPath(); g.roundRect(20 + i * (320 / view.of), 48, 320 / view.of - 5, 5, 2.5); g.fill();
  }
  g.fillStyle = "#ffffff";
  g.beginPath(); g.roundRect(20, 74, 320, 140, 16); g.fill();
  const big = view.text.length > 90 ? 18 : view.text.length > 55 ? 21 : 25;
  const high = api.lines(g, view.text, -999, 0, 288, big, { font: "body", weight: 700 }); // first only to measure
  api.lines(g, view.text, 180, 146 - high / 2 + big * 0.62, 288, big, { align: "center", colour: "#1e153f", font: "body", weight: 700 });

  g.fillStyle = "rgb(0 0 0 / 0.35)";
  g.beginPath(); g.roundRect(20, 230, 320, 14, 7); g.fill();
  g.fillStyle = left < 5 ? "#ff7a80" : "#ffe07a";
  g.beginPath(); g.roundRect(20, 230, Math.max(14, (320 * Math.max(0, left)) / view.seconds), 14, 7); g.fill();

  view.answers.forEach((text, i) => {
    const come = Math.min(1, Math.max(0, result ? 1 : shown * 5 - i * 0.35)); // one after the other
    const y = TOP + i * (HIGH + 10);
    const right = result && result.right === i + 1;
    g.globalAlpha = (result && !right && i !== given ? 0.35 : 1) * come;
    g.fillStyle = right ? "#25b56a" : result && i === given ? "#8b2b3a" : COLOURS[i];
    g.beginPath(); g.roundRect(20 + (1 - come) * 40, y, 320, HIGH, 12); g.fill();
    g.fillStyle = "rgb(0 0 0 / 0.22)";
    g.beginPath(); g.roundRect(28 + (1 - come) * 40, y + 8, 50, HIGH - 16, 8); g.fill();
    api.text(g, "ABCD"[i], 53 + (1 - come) * 40, y + HIGH / 2 + 1, 26, { align: "center" });
    const small = text.length > 26 ? 16 : 20;
    api.lines(g, text, 92 + (1 - come) * 40, y + HIGH / 2 - (text.length > 30 ? small * 0.6 : 0), 236, small, { font: "body", weight: 700 });
    if ((i === chosen && given < 0) || i === given) {
      g.strokeStyle = "#ffffff";
      g.lineWidth = 4;
      g.beginPath(); g.roundRect(20, y, 320, HIGH, 12); g.stroke();
    }
    g.globalAlpha = 1;
  });
  if (row > 1) api.text(g, t("in_a_row", row), 340, 30, 16, { align: "right", colour: "#ffe07a", font: "body" });
}

/** On the screen of a machine: a question nobody has to answer. */
function demo(input, step) {
  if (step % 420 === 1) ask({ number: 1 + (Math.floor(step / 420) % 10), of: 10, seconds: 7, score: 0, text: t("quiz_show"), answers: [t("quiz_a"), t("quiz_b"), t("quiz_c"), t("quiz_d")] });
  if (step % 420 === 260) {
    given = 2;
    result = { right: 3, gained: 140, score: 140 };
    shown = -100;
  }
}

export default { reset, update, draw, demo };

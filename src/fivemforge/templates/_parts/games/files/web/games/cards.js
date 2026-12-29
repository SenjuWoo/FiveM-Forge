// Twenty-one against the house, ten hands. The server shuffles, deals and pays; this draws what it says.
import { t } from "../kit/nui.js";

const W = 66;
const H = 94;
const SUITS = [["\u2660", "#1c2330"], ["\u2665", "#d5313d"], ["\u2663", "#1c2330"], ["\u2666", "#d5313d"]];
const RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"];
const CHIPS = { 10: "#3f86e0", 25: "#2f9e62", 50: "#c8353f" };
const HOUSE_Y = 150;
const MINE_Y = 340;

let view; // what the server said last
let cards; // { card, x, y, tx, ty, wait, turn } every card on the table
let choice; // which button is chosen
let buttons; // { id, label, move, chip? }
let busy;
let word; // { text, colour } over the table

function reset(api) {
  view = null;
  cards = [];
  buttons = [];
  choice = 0;
  busy = true;
  word = null;
  api.ready = (first) => take(first, api);
}

/** Lays the cards of the new view out; the ones that lie there already stay. */
function take(next, api) {
  busy = false;
  if (!next || next.problem) return;
  const before = view;
  view = next;
  if (view.phase === "bet") cards = [];
  let dealt = 0;
  for (const [row, y, list] of [["house", HOUSE_Y, view.house], ["player", MINE_Y, view.player]]) {
    const hidden = row === "house" && view.phase === "play" ? 1 : 0;
    const count = list.length + hidden;
    const gap = Math.min(W + 8, 250 / Math.max(1, count - 1));
    for (let i = 0; i < count; i++) {
      const card = list[i] ?? null;
      let there = cards.find((c) => c.row === row && c.i === i);
      if (!there) {
        there = { row, i, card, x: 400, y: -120, turn: card === null ? 0 : 1, wait: dealt++ * 0.13 };
        cards.push(there);
        api.sfx(1700, 900, 0.05, "triangle", 0.03, there.wait);
      } else if (there.card === null && card !== null) there.card = card; // turned over
      there.tx = 180 + (i - (count - 1) / 2) * gap;
      there.ty = y;
    }
  }
  api.score = view.chips;
  word = null;
  if (view.result) {
    const good = view.won > 0;
    word = { text: t(view.result), more: view.won ? `${good ? "+" : ""}${view.won}` : "", colour: good ? "#ffe07a" : view.won ? "#ffb1b6" : "#ffffff", wait: 0.35 + dealt * 0.13 };
    if (good) [660, 830, 990, 1320].forEach((tone, i) => api.sfx(tone, tone, 0.1, "triangle", 0.06, 0.4 + i * 0.07));
    else if (view.won) api.sfx(260, 130, 0.3, "triangle", 0.07, 0.4);
    if (good) api.burst(180, 245, "#ffe07a", 26, 240);
  }
  buttons = view.phase === "bet" ? [10, 25, 50].filter((bet) => bet <= view.chips).map((bet) => ({ id: bet, label: String(bet), move: { bet }, chip: true }))
    : view.phase === "play" ? [{ id: "hit", label: t("hit"), move: { act: "hit" } }, { id: "stand", label: t("stand"), move: { act: "stand" } }, ...(view.player.length === 2 && view.chips >= view.bet ? [{ id: "double", label: t("double"), move: { act: "double" } }] : [])]
      : view.phase === "done" ? [{ id: "next", label: t("next_hand"), move: { act: "next" } }] : [{ id: "over", label: t("cash_out"), over: true }];
  if (before?.phase !== view.phase) choice = 0;
}

const box = (i) => {
  const wide = buttons.length === 1 ? 200 : 104;
  return { x: 180 + (i - (buttons.length - 1) / 2) * (wide + 10) - wide / 2, y: 496, w: wide, h: buttons[i].chip ? 86 : 56 };
};

function press(api) {
  const button = buttons[choice];
  if (!button || busy) return;
  if (button.over) return api.over();
  busy = true;
  api.sfx(520, 640, 0.05, "square", 0.03);
  api.ask(button.move).then((next) => take(next, api));
}

function update(dt, input, api) {
  for (const c of cards) {
    if ((c.wait -= dt) > 0) continue;
    c.x += (c.tx - c.x) * Math.min(1, dt * 13);
    c.y += (c.ty - c.y) * Math.min(1, dt * 13);
    if (c.card !== null && c.turn < 1) c.turn = Math.min(1, c.turn + dt * 5);
  }
  if (word) word.wait -= dt;
  if (input.pressed.has("left")) choice = (choice + buttons.length - 1) % buttons.length || 0;
  if (input.pressed.has("right")) choice = (choice + 1) % buttons.length || 0;
  const at = input.tap ?? (input.point && input.pressed.has("a") ? null : undefined);
  if (at) {
    const hit = buttons.findIndex((_, i) => { const b = box(i); return at.x > b.x && at.x < b.x + b.w && at.y > b.y && at.y < b.y + b.h; });
    if (hit >= 0) { choice = hit; press(api); }
  } else if (at === undefined && input.pressed.has("a")) press(api);
}

function paint(g, c, api) {
  const open = c.turn > 0.5 && c.card !== null;
  g.save();
  g.translate(c.x, c.y);
  g.scale(Math.max(0.04, Math.abs(c.turn * 2 - 1)), 1);
  g.fillStyle = "rgb(0 0 0 / 0.3)";
  g.beginPath(); g.roundRect(-W / 2 + 2, -H / 2 + 5, W, H, 8); g.fill();
  g.fillStyle = open ? "#fdfaf2" : "#8f1f35";
  g.beginPath(); g.roundRect(-W / 2, -H / 2, W, H, 8); g.fill();
  if (open) {
    const [sign, colour] = SUITS[Math.floor(c.card / 13)];
    const rank = RANKS[c.card % 13];
    for (const side of [0, Math.PI]) {
      g.save();
      g.rotate(side);
      api.text(g, rank, -W / 2 + 13, -H / 2 + 17, 21, { colour, align: "center" });
      api.text(g, sign, -W / 2 + 13, -H / 2 + 35, 17, { colour, align: "center", font: "body" });
      g.restore();
    }
    api.text(g, sign, 3, 3, 42, { colour, align: "center", font: "body" });
  } else {
    g.strokeStyle = "#f0c9a0";
    g.lineWidth = 2;
    g.beginPath(); g.roundRect(-W / 2 + 5, -H / 2 + 5, W - 10, H - 10, 5); g.stroke();
    g.fillStyle = "#b23a50";
    for (let y = -3; y <= 3; y++) for (let x = -2; x <= 2; x++) {
      g.save(); g.translate(x * 11, y * 11.5); g.rotate(Math.PI / 4); g.fillRect(-3, -3, 6, 6); g.restore();
    }
  }
  g.restore();
}

function draw(g, api) {
  g.fillStyle = "#0b3b2e";
  g.fillRect(-10, -10, 380, 620);
  const light = g.createRadialGradient(180, 240, 30, 180, 240, 340);
  light.addColorStop(0, "#1c7355");
  light.addColorStop(1, "#0b3b2e");
  g.fillStyle = light;
  g.fillRect(-10, -10, 380, 620);
  g.strokeStyle = "rgb(255 236 190 / 0.35)";
  g.lineWidth = 2;
  g.beginPath(); g.arc(180, -180, 430, 0.25 * Math.PI, 0.75 * Math.PI); g.stroke();
  if (!view) return api.text(g, "...", 180, 300, 30, { align: "center" });

  api.text(g, t("house"), 180, 32, 17, { align: "center", colour: "#d8ecdf", font: "body", weight: 600 });
  if (view.houseWorth) api.text(g, view.houseWorth, 180, 62, 30, { align: "center" });
  api.text(g, t("hand_of", view.hand, view.hands), 180, 474, 15, { align: "center", colour: "#d8ecdf", font: "body", weight: 600 });
  if (view.player.length) api.text(g, view.worth, 180, 416, 30, { align: "center", colour: view.worth > 21 ? "#ffb1b6" : "#ffffff" });
  for (const c of cards) paint(g, c, api);
  if (view.phase === "bet") {
    api.text(g, t("your_bet"), 180, 250, 30, { align: "center", font: "display" });
    api.lines(g, t("bet_how"), 180, 290, 280, 16, { align: "center", colour: "#d8ecdf", font: "body", weight: 500 });
  }
  if (word && word.wait <= 0) {
    g.fillStyle = "rgb(4 24 18 / 0.86)";
    g.beginPath(); g.roundRect(60, 214, 240, 62, 12); g.fill();
    api.text(g, `${word.text} ${word.more}`.trim(), 180, 246, 27, { align: "center", colour: word.colour, font: "display" });
  }
  buttons.forEach((button, i) => {
    const b = box(i);
    const on = i === choice;
    g.globalAlpha = busy ? 0.5 : 1;
    if (button.chip) {
      const x = b.x + b.w / 2;
      const y = b.y + 42;
      g.fillStyle = "rgb(0 0 0 / 0.3)";
      g.beginPath(); g.arc(x, y + 5, 38, 0, 7); g.fill();
      g.fillStyle = CHIPS[button.id];
      g.beginPath(); g.arc(x, y, 38, 0, 7); g.fill();
      g.strokeStyle = "#ffffff";
      g.lineWidth = 7;
      g.setLineDash([12, 17.85]);
      g.beginPath(); g.arc(x, y, 34, 0, 2 * Math.PI); g.stroke();
      g.setLineDash([]);
      api.text(g, button.label, x, y + 1, 27, { align: "center" });
      if (on) { g.strokeStyle = "#ffe07a"; g.lineWidth = 3; g.beginPath(); g.arc(x, y, 43, 0, 7); g.stroke(); }
    } else {
      g.fillStyle = on ? "#ffe07a" : "#0a2c22";
      g.beginPath(); g.roundRect(b.x, b.y, b.w, b.h, 10); g.fill();
      api.text(g, button.label, b.x + b.w / 2, b.y + b.h / 2 + 1, 18, { align: "center", colour: on ? "#152019" : "#ffffff", font: "body" });
    }
    g.globalAlpha = 1;
  });
  if (view.bet) api.text(g, t("bet_is", view.bet), 180, 575, 16, { align: "center", colour: "#d8ecdf", font: "body", weight: 600 });
}

/** On the screen of a machine: a hand that was played before. */
const SHOW = [
  { phase: "bet", hand: 3, hands: 10, chips: 140, bet: 0, player: [], house: [] },
  { phase: "play", hand: 3, hands: 10, chips: 115, bet: 25, player: [9, 20], worth: 18, house: [38] },
  { phase: "done", hand: 3, hands: 10, chips: 165, bet: 25, player: [9, 20], worth: 18, house: [38, 4, 48], houseWorth: 25, won: 25, result: "won" },
];
function demo(input, step, api) {
  if (step % 150 === 1) take(SHOW[Math.floor(step / 150) % 3], api);
}

export default { reset, update, draw, demo };

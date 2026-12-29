// Around the game: the first view, the score, pause, the end, records and duels. The games themselves are in games/.
import { h, icon } from "./kit/dom.js";
import { change, focusFirst, listen, number, onBack, post, settings, start, t } from "./kit/nui.js";
import { create } from "./kit/arcade.js";
//@if place=phone
import { bar, body, inside } from "./kit/phone.js";
//@end
import { empty, face } from "./kit/parts.js";
import { sound } from "./kit/sound.js";
import { GAMES } from "./games/index.js";

const app = document.getElementById("app");
//@if place=cabinet
const machine = new URLSearchParams(location.search).get("screen"); // this copy is the screen of a machine in the world: it only shows
if (machine) document.documentElement.classList.add("machine");
//@end
const loaded = await start();
const list = loaded.config?.games ?? [];
//@if place=phone
const screen = body(app);
//@else
const screen = h("div.k-app.cabinet");
app.append(screen);
//@end

const canvas = h("canvas.field", { width: 360, height: 600, "aria-label": t("field") });
let game = list[0]?.id; // which one is shown
let home = null; // what the server says about it: best, board, duels
let round = null; // { round, seed, duel, first }
let api = null; // the running game of the kit
let view = "home";
let fixed = false; // a machine has one game, a phone lets the player choose

const info = (id) => list.find((one) => one.id === id) ?? { id, icon: "device-gamepad-2" };
const problem = (answer) => t(answer?.problem ?? "no_answer");
const button = (kind, name, text, act, go, more) => h(`button.k-btn${kind}`, { type: "button", data: { act }, onclick: go, ...more }, name && icon(name), text);

// ---- the running game -------------------------------------------------------------------------------------------------

const points = h("output.k-num.points", null, "0");
const best = h("span.k-num.best");
const quiet = () => h("button.k-x", { type: "button", "aria-label": t("sound"), "aria-pressed": String(settings.sound !== false), data: { act: "sound" }, onclick(e) {
  change({ sound: settings.sound === false });
  e.currentTarget.replaceWith(quiet());
} }, icon(settings.sound === false ? "volume-off" : "volume"));

async function play(duel) {
  if (busy) return;
  busy = true;
  const answer = await post("begin", { game, duel: duel?.id });
  busy = false;
  if (!answer || answer.problem) return say(problem(answer));
  round = answer;
  if (duel) game = duel.game;
  api?.destroy();
  api = create(canvas, GAMES[game], {
    ask: (move) => post("turn", { round: round.round, move }),
    onScore(score) {
      points.textContent = number(score);
      points.classList.toggle("is-best", home && score > home.best && home.best > 0);
    },
    onPause: () => layer("pause"),
    onResume: () => layer(null),
    onOver: end,
  });
  best.textContent = round.duel ? t("to_beat", number(round.duel.score)) : t("best_is", number(home?.best ?? 0));
  view = "play";
  screen.replaceChildren(h("header.score", null, h("button.k-x", { type: "button", "aria-label": t("pause"), data: { act: "pause" }, onclick: () => api.pause() }, icon("player-pause")), h("div", null, points, best), quiet()), h("div.well", null, canvas, cover));
  layer(null);
  post("playing", { on: true });
  api.start(round.seed);
  api.ready?.(round.first); // games the server decides begin with what it says
  canvas.focus();
}
let busy = false;

// What lies over the field: pause, or the end of the round.
const cover = h("div.cover");
let result = null;

async function end(score) {
  sound("notify");
  post("playing", { on: false });
  result = null;
  layer("over");
  result = (await post("finish", { round: round.round, score })) ?? {};
  if (result.board) home = { ...home, best: result.best, rank: result.rank, board: result.board };
  if (view === "play" && api?.state === "over") {
    if (result.record || (result.duel && result.score > result.duel.score)) sound("success");
    layer("over");
  }
}

function layer(what) {
  cover.hidden = !what;
  if (what === "pause") cover.replaceChildren(h("div.k-plate.k-stack.card", null, h("h2.k-h2", null, t("paused")), button(".is-go.is-wide", "player-play", t("go_on"), "resume", () => { api.resume(); canvas.focus(); }), button(".is-wide", null, t("give_up"), "leave", () => { api.over(); })));
  if (what === "over") {
    const duel = result?.duel;
    const won = duel && result.score - duel.score;
    const title = !result ? t("counting") : result.problem ? problem(result) : duel ? t(won > 0 ? "duel_won" : won < 0 ? "duel_lost" : "duel_even") : result.record ? t("record") : t("over");
    cover.replaceChildren(h("div.k-plate.k-stack.card", null, h("h2.k-h2", null, title), h("strong.k-num.final", null, number(result?.score ?? Math.floor(api.score))),
      duel ? h("p.k-muted", null, t("other_had", duel.name, number(duel.score))) : result?.rank && h("p.k-muted", null, t("rank_is", result.rank)),
      button(".is-go.is-wide", "refresh", t("again"), "again", () => play(), { disabled: !result }), h("div.k-line", null, button(".is-grow", "swords", t("challenge"), "challenge", choose, { disabled: !result?.board }), button(".is-grow", "trophy", t("records"), "leave", show))));
  }
  if (what) focusFirst();
}

// ---- views ------------------------------------------------------------------------------------------------------------

const said = h("p.k-said.note", { role: "status" });
function say(text, good = false) {
  said.textContent = text;
  said.className = `k-said note ${good ? "is-good" : "is-bad"}`;
}

/** Records and duels of the chosen game. */
async function show() {
  view = "home";
  post("playing", { on: false });
  const answer = await post("home", { game });
  if (view !== "home") return;
  if (answer && !answer.problem) home = answer;
  say(answer && !answer.problem ? "" : problem(answer));
  drawHome();
}

function drawHome() {
  const one = info(game);
  const rows = home?.board ?? [];
  screen.replaceChildren(
//@if place=phone
    bar(t("title"), { act: quiet() }),
//@else
    h("header.k-bar-top", null, h("h1", null, t("title")), quiet(), h("button.k-x", { type: "button", "aria-label": t("close"), data: { act: "close" }, onclick: () => post("close") }, icon("x"))),
//@end
    h("div.k-view.k-stack", null,
      list.length > 1 && !fixed && h("div.shelf", null, list.map((other) => h("button.k-chip", { type: "button", "aria-pressed": String(other.id === game), data: { game: other.id }, onclick: () => { game = other.id; show(); } }, icon(other.icon), t(other.id)))),
      h("section.hero", { data: { game } }, h("span.k-badge.sign", null, icon(one.icon)), h("h2", null, t(game)), h("p", null, t(`${game}_how`)), button(".is-go.is-wide.big", "player-play", loaded.config?.price ? t("play_for", loaded.config.price) : t("play"), "play", () => play(), { "data-first": "" }), said),
      home?.duels?.length > 0 && h("section.k-stack.duels", null, h("h3.k-h3", null, t("duels")), home.duels.map((duel) => h("button.k-cell", { type: "button", data: { duel: duel.id }, onclick: () => play(duel) }, face(duel.name), h("span.is-grow", null, h("strong", null, duel.name), h("small", null, `${t(duel.game)}: ${t("to_beat", number(duel.score))}`)), icon("swords")))),
      h("section.k-stack.board", null, h("h3.k-h3", null, t("records")), rows.length ? h("ol", null, rows.map((row) => h(`li${row.me ? ".is-me" : ""}`, null, h("b.k-num", null, row.rank), h("span.is-grow", null, row.name), h("span.k-num", null, number(row.score))))) : empty(t("no_records"), t("no_records_hint"), "trophy"))));
  focusFirst();
}

/** Who gets the challenge. */
async function choose() {
  const answer = await post("players");
  if (view !== "play") return;
  const players = answer?.players ?? [];
  cover.replaceChildren(h("div.k-plate.k-stack.card.pick", null, h("h2.k-h2", null, t("challenge_whom")), said, players.length ? h("div.k-scroll", null, players.map((one) => h("button.k-cell", { type: "button", data: { player: one.id }, async onclick() {
    const sent = await post("challenge", { target: one.id });
    if (!sent?.ok) return say(problem(sent));
    sound("success");
    result = { ...result, board: null };
    layer("over");
    cover.querySelector(".card").append(h("p.k-said.is-good", { role: "status" }, t("challenged_is", one.name)));
  } }, face(one.name), h("strong.is-grow", null, one.name), icon("swords")))) : empty(t("nobody_here"), "", "users"), button("", null, t("back"), "back", () => layer("over"))));
  say("");
  focusFirst();
}

onBack(() => {
  if (view !== "play") return false;
  if (api.state === "play") api.pause();
  else if (api.state === "pause") { api.resume(); canvas.focus(); }
  else show();
  return true;
});

function leave() {
  if (view === "play" && (api?.state === "play" || api?.state === "pause")) api.over(); // the round counts as it is
  api?.destroy();
  api = null;
  view = "away";
}

listen({
  open(data) {
    if (data.game) {
      game = data.game;
      fixed = true;
    }
    app.hidden = false;
    say("");
    drawHome();
    show();
    sound("open");
  },
  close() {
    app.hidden = true;
    leave();
  },
  /** Somebody answered a challenge, or sent one, while the page is open. */
  duel(duel) {
    if (view === "home") say(t(duel.score > duel.mine ? "duel_lost_to" : "duel_won_over", duel.name, number(duel.score)), duel.score <= duel.mine);
  },
  challenged() { if (view === "home") show(); },
});
//@if place=phone
if (inside) app.hidden = false;
//@end
//@if place=cabinet

// The screen of a machine: the game plays itself, and says who is playing.
if (machine) {
  app.hidden = false;
  view = "machine";
  const line = h("p.call");
  screen.replaceChildren(h("header", null, h("h1", null, t(machine)), line), h("div.well", null, canvas), h("aside", null, h("h2", null, t("records")), h("ol.tops")));
  create(canvas, GAMES[machine]).show();
  const tell = (name) => { line.textContent = name ? t("is_playing", name) : t("insert"); line.classList.toggle("is-on", Boolean(name)); };
  tell();
  listen({
    playing: ({ name }) => tell(name),
    board: (rows) => screen.querySelector(".tops").replaceChildren(...rows.slice(0, 5).map((row) => h("li", null, h("span", null, row.name), h("b.k-num", null, number(row.score))))),
  });
}
//@end

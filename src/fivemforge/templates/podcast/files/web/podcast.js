// The player: shows and episodes from the client script, one audio element, and the place of each episode kept by the script.
import { h, icon, keys } from "./kit/dom.js";
import { change, focusFirst, listen, onStep, post, settings, start, t } from "./kit/nui.js";

const app = document.getElementById("app");
const loaded = (await start()) ?? {};
const shows = (loaded.config?.shows ?? []).filter((show) => show && show.id && Array.isArray(show.episodes));
let last = loaded.config?.last ?? null;

const audio = new Audio();
audio.preload = "metadata";
audio.hidden = true;
document.body.append(audio);

let cur = null; // { show, ep }: the episode the player shows
let pending = 0; // seconds to seek to once the length of the file is known
let dragging = false;
let savedAt = performance.now();
let token = 0; // rises with each load, so a slow file never replaces the one chosen after it

// Files of the resource are fetched once and played from memory, so seeking works everywhere; web links play as they come.
const sources = new Map();
function source(url) {
  if (/^https?:\/\//i.test(url)) return Promise.resolve(url);
  if (!sources.has(url)) {
    sources.set(url, fetch(url)
      .then((response) => {
        if (!response.ok) throw new Error(String(response.status));
        return response.blob();
      })
      .then((blob) => URL.createObjectURL(blob))
      .catch((error) => {
        sources.delete(url);
        throw error;
      }));
  }
  return sources.get(url);
}

const clamp01 = (value) => (Number.isFinite(Number(value)) && Number(value) >= 0 && Number(value) <= 1 ? Number(value) : 0.8);
const rate = (value) => (Number.isFinite(Number(value)) && Number(value) >= 0.5 && Number(value) <= 2 ? Number(value) : 1);

function clock(seconds) {
  const whole = Math.max(0, Math.floor(Number(seconds) || 0));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

function found(showId, epId) {
  const show = shows.find((one) => one.id === showId);
  const ep = show?.episodes.find((one) => one.id === epId);
  return show && ep ? { show, ep } : null;
}

// ---- the page -----------------------------------------------------------------------------------------------------

const nowTitle = h("div.now-title", null, t("none"));
const seek = h("input.k-range.seek", { type: "range", min: 0, max: 0, step: 0.1, value: 0, "aria-label": t("seek"), disabled: true });
const times = h("span.times", null, "0:00 / 0:00");
const playBtn = h("button.k-btn.is-go.play", { type: "button", "aria-label": t("play") }, t("play"));
const prevBtn = h("button.k-btn.prev", { type: "button", "aria-label": t("previous"), title: t("previous") }, t("prev"));
const backBtn = h("button.k-btn.back", { type: "button", "aria-label": t("back"), title: t("back") }, t("back_short"));
const forwardBtn = h("button.k-btn.forward", { type: "button", "aria-label": t("forward"), title: t("forward") }, t("forward_short"));
const nextBtn = h("button.k-btn.next", { type: "button", "aria-label": t("next"), title: t("next") }, t("next_short"));
const speedSelect = h("select.k-input.speed", { "aria-label": t("speed") }, ["0.75", "1", "1.25", "1.5", "2"].map((value) => h("option", { value }, `${value}×`)));
speedSelect.value = String(rate(settings.speed ?? 1));
const volume = h("input.k-range.volume", { type: "range", min: 0, max: 1, step: 0.05, value: clamp01(settings.volume), "aria-label": t("volume") });

const showList = h("ul.show-list.k-scroll");
const episodeList = h("ul.episode-list.k-scroll");
const episodeTitle = h("h2.k-h3.list-title", null, t("episodes"));
const showsLabel = h("h2.k-h3", null, t("shows"));

const player = h("footer.player", null,
  h("div.now", null, h("span.k-h3", null, t("now")), nowTitle),
  h("div.timeline", null, seek, times),
  h("div.controls", null,
    prevBtn, backBtn, playBtn, forwardBtn, nextBtn,
    h("label", null, t("speed"), speedSelect),
    h("label", null, t("volume"), volume),
    keys(["Esc", t("close")], ["PgUp", t("previous")], ["PgDn", t("next")])));

const win = h("section.k-win.podcast", { "aria-label": t("title") },
  h("header.k-head", null, icon("microphone"), h("div.k-title", null, h("h1", null, t("title"))), h("button.k-x", { type: "button", "aria-label": t("close"), onclick: () => post("close") }, icon("x"))),
  h("div.pod-body", null,
    h("nav.pod-shows", { "aria-label": t("shows") }, showsLabel, showList),
    h("section.pod-list", { "aria-label": t("episodes") }, episodeTitle, episodeList)),
  player);
app.append(win);

// ---- shows and episodes --------------------------------------------------------------------------------------------

const progress = (ep) => {
  const saved = ep.saved;
  if (!saved || !(saved.position > 0)) return "";
  return saved.duration > 0 ? `${clock(saved.position)} / ${clock(saved.duration)}` : clock(saved.position);
};

function drawShows() {
  showList.replaceChildren(...shows.map((show) =>
    h("li", null, h("button.show-btn" + (cur?.show.id === show.id ? ".on" : ""), { type: "button", data: { show: show.id }, onclick: () => drawEpisodes(show) },
      h("span.show-title", null, show.title),
      h("span.show-author", null, show.author ?? ""),
      h("span.show-count", { "aria-label": t("count", show.episodes.length) }, String(show.episodes.length))))));
}

function drawEpisodes(show) {
  if (!show) {
    episodeList.replaceChildren();
    return;
  }
  episodeTitle.textContent = show.title;
  episodeList.replaceChildren(...show.episodes.map((ep) => {
    const on = cur && cur.show.id === show.id && cur.ep.id === ep.id;
    ep.at = h("span.episode-at", null, progress(ep));
    ep.row = h("button.episode" + (on ? ".on" : ""), { type: "button", data: { show: show.id, episode: ep.id }, onclick: () => load(show, ep, true) },
      h("span.episode-title", null, ep.title), ep.at);
    return h("li", null, ep.row);
  }));
  const first = episodeList.querySelector("button");
  if (first) first.dataset.first = "";
}

let currentShow = shows.find((show) => show.id === last?.show) ?? shows[0] ?? null;
if (!shows.length) {
  episodeList.replaceChildren(h("li", null, h("div.k-empty", null, h("strong", null, t("empty")), h("span", null, t("empty_hint")))));
}

// ---- the audio -----------------------------------------------------------------------------------------------------

function touch() {
  if (!cur) return;
  const position = pending > 0 ? pending : Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
  const duration = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
  cur.ep.saved = { position, speed: rate(audio.playbackRate), duration };
  last = { show: cur.show.id, episode: cur.ep.id };
  if (cur.ep.at) cur.ep.at.textContent = progress(cur.ep);
  post("save", { show: cur.show.id, episode: cur.ep.id, position, speed: rate(audio.playbackRate), duration });
  savedAt = performance.now();
}

function draw() {
  const length = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
  const position = pending > 0 ? pending : Number.isFinite(audio.currentTime) ? audio.currentTime : 0;
  if (!dragging) seek.value = String(Math.min(position, length || position));
  times.textContent = length ? `${clock(position)} / ${clock(length)}` : clock(position);
  const playing = !!cur && !audio.paused && !audio.ended;
  win.classList.toggle("playing", playing);
  playBtn.textContent = playing ? t("pause") : t("play");
  playBtn.setAttribute("aria-label", playing ? t("pause") : t("play"));
  const index = cur ? cur.show.episodes.indexOf(cur.ep) : -1;
  prevBtn.disabled = index <= 0;
  nextBtn.disabled = index < 0 || index >= cur.show.episodes.length - 1;
  seek.disabled = !cur || length === 0;
  playBtn.disabled = !shows.length;
  for (const ep of shows.flatMap((show) => show.episodes)) {
    if (ep.row) ep.row.classList.toggle("on", !!cur && cur.ep === ep);
  }
  for (const button of showList.querySelectorAll(".show-btn")) button.classList.toggle("on", !!cur && button.dataset.show === cur.show.id);
}

function resume() {
  const played = audio.play();
  if (played?.catch) played.catch(() => {});
}

async function load(show, ep, autoplay) {
  touch();
  const mine = ++token;
  cur = { show, ep };
  const saved = ep.saved ?? {};
  const rateNow = rate(saved.speed ?? 1);
  audio.playbackRate = rateNow;
  audio.defaultPlaybackRate = rateNow;
  speedSelect.value = String(rateNow);
  pending = Math.max(0, Number(saved.position) || 0);
  nowTitle.textContent = `${show.title} — ${ep.title}`;
  drawShows();
  drawEpisodes(show);
  draw();

  let url;
  try {
    url = await source(ep.url ?? `audio/${ep.file}`);
  } catch {
    if (mine === token) {
      nowTitle.textContent = t("failed");
      draw();
    }
    return;
  }
  if (mine !== token) return; // another episode was asked for while this one was loading

  audio.src = url;
  audio.load();
  if (autoplay) resume();
  draw();
}

function step(direction) {
  if (!cur) {
    const show = shows[0];
    if (show?.episodes[0]) load(show, show.episodes[0], true);
    return;
  }
  const ep = cur.show.episodes[cur.show.episodes.indexOf(cur.ep) + direction];
  if (ep) load(cur.show, ep, true);
}

function jump(by) {
  if (!cur) return;
  const length = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
  audio.currentTime = Math.min(Math.max((audio.currentTime || 0) + by, 0), length || 1e9);
  touch();
  draw();
}

function seekPending() {
  if (!(pending > 0)) return;
  const length = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
  if (length > 0 && pending >= length - 0.5) {
    pending = 0;
    return;
  }
  if (audio.readyState < 2) return;
  try {
    audio.currentTime = pending;
  } catch {
    pending = 0;
  }
}

audio.addEventListener("loadedmetadata", () => {
  const length = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
  if (length > 0) seek.max = String(length);
  seekPending();
  draw();
});
audio.addEventListener("canplay", seekPending);
audio.addEventListener("canplaythrough", seekPending);
audio.addEventListener("seeked", () => {
  pending = 0;
  draw();
});
audio.addEventListener("timeupdate", () => {
  if (pending > 0 && (Math.abs(audio.currentTime - pending) < 0.5 || !audio.paused)) pending = 0;
  if (!dragging) draw();
  if (cur && pending === 0 && performance.now() - savedAt > 5000) touch();
});
audio.addEventListener("play", draw);
audio.addEventListener("pause", () => {
  if (audio.readyState >= 1) touch(); // not when a new file just replaced the old one
  draw();
});
audio.addEventListener("error", () => {
  if (cur) nowTitle.textContent = t("failed");
  draw();
});
audio.addEventListener("ended", () => {
  if (!cur) return;
  const { show, ep } = cur;
  const duration = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : 0;
  ep.saved = { position: 0, speed: rate(audio.playbackRate), duration };
  if (ep.at) ep.at.textContent = "";
  post("save", { show: show.id, episode: ep.id, position: 0, speed: rate(audio.playbackRate), duration });
  last = { show: show.id, episode: ep.id };
  savedAt = performance.now();
  const next = show.episodes[show.episodes.indexOf(ep) + 1];
  if (next) {
    cur = null;
    load(show, next, true);
  } else {
    draw();
  }
});

// ---- controls ------------------------------------------------------------------------------------------------------

playBtn.addEventListener("click", () => {
  if (!cur) return step(1);
  if (audio.paused || audio.ended) {
    if (audio.ended) audio.currentTime = 0;
    resume();
  } else {
    audio.pause();
  }
});
prevBtn.addEventListener("click", () => step(-1));
nextBtn.addEventListener("click", () => step(1));
backBtn.addEventListener("click", () => jump(-15));
forwardBtn.addEventListener("click", () => jump(15));
speedSelect.addEventListener("change", () => {
  audio.playbackRate = rate(speedSelect.value);
  change({ speed: audio.playbackRate });
  touch();
  draw();
});
volume.addEventListener("input", () => {
  const value = clamp01(volume.value);
  audio.volume = value;
  change({ volume: value });
});
seek.addEventListener("input", () => {
  dragging = true;
  const length = Number.isFinite(audio.duration) ? audio.duration : 0;
  if (cur && length > 0) audio.currentTime = Math.min(Math.max(Number(seek.value), 0), length);
  times.textContent = `${clock(seek.value)} / ${length ? clock(length) : "0:00"}`;
});
seek.addEventListener("change", () => {
  dragging = false;
  touch();
  draw();
});

// ---- what the client script sends ----------------------------------------------------------------------------------

listen({
  open(data) {
    app.hidden = false;
    const asked = data?.play && found(data.play.show, data.play.episode);
    if (asked) {
      currentShow = asked.show;
      drawShows();
      load(asked.show, asked.ep, true);
    } else if (!cur && last && found(last.show, last.episode)) {
      const it = found(last.show, last.episode);
      currentShow = it.show;
      drawShows();
      load(it.show, it.ep, false);
    } else {
      drawShows();
      drawEpisodes(currentShow);
    }
    focusFirst();
  },
  close() {
    touch();
    audio.pause();
    app.hidden = true;
  },
});

onStep((direction) => step(direction));

drawShows();
drawEpisodes(currentShow);
draw();
for (const ep of shows.flatMap((show) => show.episodes)) void source(ep.url ?? `audio/${ep.file}`).catch(() => {});

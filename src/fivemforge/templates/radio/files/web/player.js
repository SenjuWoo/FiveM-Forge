// Plays the list the client script sends: starts what is new, stops what is missing, moves the rest. The page shows nothing.
// @ts-check

/** @typedef {{ id: string, url: string, since: number, gain: number, pan: number }} Sound */
/** @typedef {{ url: string, since: number, move: (sound: Sound) => void, stop: () => void }} Player */

const RETRY = 5000;
const SMOOTH = 0.06; // seconds; hides the steps between two messages

const context = new AudioContext();
/** @type {Map<string, Player>} */
const playing = new Map();
/** @type {Map<string, Promise<string>>} */
const files = new Map();
const reported = new Set();

/** FiveM serves a file only as a whole, and a sound that comes like that cannot start in the middle. From memory it can.
 * @param {string} url */
async function inMemory(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return URL.createObjectURL(await response.blob());
}

/** @param {string} url @param {string} reason */
function report(url, reason) {
  if (reported.has(url)) return;
  reported.add(url);
  fetch(`https://${window["GetParentResourceName"]?.() ?? location.hostname.replace(/^cfx-nui-/, "")}/failed`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, reason }),
  });
}

/** @param {Sound} sound
 * @param {number} offset what the server's clock is ahead of this PC's, in seconds
 * @returns {Player} */
function start({ url, since }, offset) {
  const audio = new Audio();
  const stream = /^https?:/.test(url);
  let again = 0;

  /** @type {Player["move"]} */
  let move = ({ gain }) => void (audio.volume = gain);
  if (!stream) {
    // Web Audio mutes a stream whose server sends no CORS header, so only our own files get a direction.
    const pan = new StereoPannerNode(context);
    const gain = new GainNode(context, { gain: 0 });
    context.createMediaElementSource(audio).connect(pan).connect(gain).connect(context.destination);
    move = (sound) => {
      gain.gain.setTargetAtTime(sound.gain, context.currentTime, SMOOTH);
      pan.pan.setTargetAtTime(sound.pan, context.currentTime, SMOOTH);
    };
  }

  let stopped = false;
  const load = async () => {
    try {
      if (!stream && !files.has(url)) files.set(url, inMemory(url));
      const source = stream ? url : await files.get(url);
      if (stopped) return;
      audio.src = source ?? "";
      await audio.play();
    } catch (error) {
      if (!stopped) report(url, audio.error?.message || String(error));
    }
  };
  const retry = () => {
    clearTimeout(again);
    again = window.setTimeout(load, RETRY);
  };
  audio.loop = !stream;
  audio.addEventListener("loadedmetadata", () => {
    if (!stream) audio.currentTime = Math.max(0, Date.now() / 1000 + offset - since) % audio.duration;
  });
  audio.addEventListener("ended", retry);
  audio.addEventListener("error", () => {
    if (stream && !stopped) retry();
  });

  document.body.append(audio);
  load();
  return {
    url,
    since,
    move,
    stop() {
      stopped = true;
      clearTimeout(again);
      audio.pause();
      audio.removeAttribute("src");
      audio.load(); // closes the connection of a stream
      audio.remove();
    },
  };
}

window.addEventListener("message", ({ data }) => {
  if (data?.action !== "mix") return;

  /** @type {{ now: number, list: Sound[] }} */
  const { now, list } = data.data;
  for (const [id, player] of playing) {
    const sound = list.find((one) => one.id === id);
    if (sound && sound.url === player.url && sound.since === player.since) continue;
    player.stop();
    playing.delete(id);
  }
  for (const sound of list) {
    const player = playing.get(sound.id) ?? start(sound, now - Date.now() / 1000);
    playing.set(sound.id, player);
    player.move(sound);
  }
});

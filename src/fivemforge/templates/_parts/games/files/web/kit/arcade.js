// The game kit: a canvas, sixty steps a second on every screen, one input for keys, mouse, finger and controller.
// A game is an object with reset(api), update(dt, input, api) and draw(g, api). `fivemforge guide games` explains it.
// @ts-check
import { listen, settings } from "./nui.js";

const STEP = 1 / 60;
const TAU = Math.PI * 2;
/** @type {Record<string, string>} */
const KEYS = {
  ArrowLeft: "left", KeyA: "left", ArrowRight: "right", KeyD: "right", ArrowUp: "up", KeyW: "up", ArrowDown: "down", KeyS: "down",
  Space: "a", Enter: "a", KeyE: "a", ShiftLeft: "b", ShiftRight: "b", KeyQ: "b",
};
/** @type {Record<string, string>} */
const PAD = { accept: "a", next: "b", previous: "b" };

export const clamp = (/** @type {number} */ v, /** @type {number} */ least, /** @type {number} */ most) => Math.min(most, Math.max(least, v));

/** Numbers from 0 to 1 that follow from a seed: two players with the same seed get the same game.
 * @param {number} seed */
export function dice(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** A picture out of letters: every letter is one pixel with the colour of `palette`, a dot or space is empty.
 * @param {string[]} rows
 * @param {Record<string, string>} palette */
export function sprite(rows, palette) {
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(...rows.map((r) => r.length));
  canvas.height = rows.length;
  const g = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  rows.forEach((row, y) => [...row].forEach((letter, x) => {
    if (!palette[letter]) return;
    g.fillStyle = palette[letter];
    g.fillRect(x, y, 1, 1);
  }));
  return canvas;
}

/**
 * @typedef {{ x: number, y: number }} Point
 * @typedef {{ x: number, y: number, a: boolean, b: boolean, pressed: Set<string>, point: Point | null, tap: Point | null }} Input
 *   x and y are -1, 0 or 1; pressed holds what went down since the last step, a swipe counts as a direction;
 *   point is where the mouse or finger is held, tap where it was let go without a swipe
 * @typedef {{ reset(api: any): void, update(dt: number, input: Input, api: any): void, draw(g: CanvasRenderingContext2D, api: any): void,
 *   demo?: (input: Input, step: number, api: any) => void }} Game demo presses the keys itself: for the screen of a machine and for tests
 */

/**
 * @param {HTMLCanvasElement} canvas
 * @param {Game} game
 * @param {{ width?: number, height?: number, onStart?: () => void, onPause?: () => void, onResume?: () => void, onScore?: (score: number) => void,
 *   onOver?: (score: number) => void, ask?: (move: any) => Promise<any> }} [options] ask: a question to the server, for games it decides
 */
export function create(canvas, game, options = {}) {
  const W = options.width ?? 360;
  const H = options.height ?? 600;
  const g = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d", { alpha: false }));
  const style = getComputedStyle(canvas);
  /** @type {(() => void)[]} */
  const off = [];
  const held = new Set();
  /** @type {Input} */
  const input = { x: 0, y: 0, a: false, b: false, pressed: new Set(), point: null, tap: null };
  /** @type {"ready" | "play" | "pause" | "over" | "gone"} */
  let state = "ready";
  let frame = 0;
  let last = 0;
  let rest = 0; // seconds that are not simulated yet
  let steps = 0;
  let score = 0;
  let shake = 0;
  let playsItself = false;
  let still = false; // after `advance`: the round waits for a key, so a picture shows the same moment every time
  let random = dice(1);
  /** @type {Point | null} */
  let from = null;
  /** @type {AudioContext | undefined} */
  let audio;
  /** @type {{ x: number, y: number, vx: number, vy: number, left: number, life: number, size: number, colour: string, text?: string }[]} */
  let bits = [];

  function axes() {
    input.x = Number(held.has("right")) - Number(held.has("left"));
    input.y = Number(held.has("down")) - Number(held.has("up"));
    input.a = held.has("a");
    input.b = held.has("b");
  }
  function press(/** @type {string} */ key) {
    if (!held.has(key)) input.pressed.add(key);
    held.add(key);
    axes();
    if (still) run();
  }
  function release(/** @type {string} */ key) {
    held.delete(key);
    axes();
  }
  /** @param {EventTarget} target @param {string} name @param {(e: any) => void} fn @param {boolean} [capture] */
  function on(target, name, fn, capture = false) {
    target.addEventListener(name, fn, capture);
    off.push(() => target.removeEventListener(name, fn, capture));
  }
  /** @param {PointerEvent} e @returns {Point} */
  function at(e) {
    const r = canvas.getBoundingClientRect();
    return { x: ((e.clientX - r.left) * W) / r.width, y: ((e.clientY - r.top) * H) / r.height };
  }

  // While a round runs, keys belong to the game: capture, before the page moves its focus with the arrows.
  on(window, "keydown", (e) => {
    const key = KEYS[e.code];
    if (state !== "play" || playsItself || !key) return;
    press(key);
    e.preventDefault();
    e.stopImmediatePropagation();
  }, true);
  on(window, "keyup", (e) => KEYS[e.code] && release(KEYS[e.code]));
  off.push(listen({ // the controller, from Page.game(true)
    paddown(key) {
      if (key === "back") api.pause();
      else if (state === "play") press(PAD[key] ?? key);
    },
    padup: (key) => release(PAD[key] ?? key),
  }));
  on(canvas, "pointerdown", (e) => {
    if (playsItself) return;
    canvas.setPointerCapture(e.pointerId);
    from = input.point = at(e);
    press("a");
  });
  on(canvas, "pointermove", (e) => { if (from) input.point = at(e); });
  on(canvas, "pointerup", (e) => {
    if (!from) return;
    const to = at(e);
    const dx = to.x - from.x;
    const dy = to.y - from.y;
    if (Math.hypot(dx, dy) > 24) input.pressed.add(Math.abs(dx) > Math.abs(dy) ? (dx > 0 ? "right" : "left") : dy > 0 ? "down" : "up");
    else input.tap = to;
    from = input.point = null;
    release("a");
  });
  const lost = () => {
    held.clear();
    from = input.point = null;
    axes();
    if (!playsItself) api.pause();
  };
  on(canvas, "pointercancel", () => { from = input.point = null; release("a"); });
  on(window, "blur", lost);
  on(document, "visibilitychange", () => document.hidden && lost());

  const size = new ResizeObserver(() => {
    const sharp = clamp((devicePixelRatio * canvas.clientWidth) / W, 1, 3); // more than three pixels for one is only work
    canvas.width = Math.round(W * sharp);
    canvas.height = Math.round(H * sharp);
    draw();
  });
  size.observe(canvas);
  off.push(() => size.disconnect());

  function draw() {
    const k = canvas.width / W;
    g.setTransform(k, 0, 0, canvas.height / H, 0, 0);
    if (shake > 0 && !settings.calm) g.translate((Math.random() - 0.5) * shake, (Math.random() - 0.5) * shake);
    g.imageSmoothingEnabled = false;
    g.globalAlpha = 1;
    game.draw(g, api);
    for (const bit of bits) {
      g.globalAlpha = clamp(bit.left / bit.life, 0, 1);
      if (bit.text) api.text(g, bit.text, bit.x, bit.y, bit.size, { colour: bit.colour, align: "center", shade: true });
      else {
        g.fillStyle = bit.colour;
        g.fillRect(bit.x - bit.size / 2, bit.y - bit.size / 2, bit.size, bit.size);
      }
    }
    g.globalAlpha = 1;
  }

  function tick(/** @type {Game["demo"] | undefined} */ act) {
    act?.(input, steps, api);
    game.update(STEP, input, api);
    input.pressed.clear();
    input.tap = null;
    steps++;
    shake = Math.max(0, shake - 40 * STEP);
    for (const bit of bits) {
      bit.x += bit.vx * STEP;
      bit.y += bit.vy * STEP;
      if (!bit.text) bit.vy += 500 * STEP;
      bit.left -= STEP;
    }
    if (bits.length) bits = bits.filter((bit) => bit.left > 0);
  }

  function next(/** @type {number} */ now) {
    if (state !== "play") return;
    frame = requestAnimationFrame(next);
    rest += clamp((now - last) / 1000, 0, 0.1); // after a hitch the game goes on, it does not jump
    last = now;
    while (rest >= STEP && state === "play") {
      tick(playsItself ? game.demo : undefined);
      rest -= STEP;
    }
    api.part = rest / STEP;
    draw();
  }
  function run() {
    still = false;
    last = performance.now();
    rest = 0;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(next);
  }
  function begin(/** @type {number} */ seed) {
    random = dice(seed);
    score = steps = shake = 0;
    bits = [];
    held.clear();
    axes();
    input.pressed.clear();
    input.tap = null;
    game.reset(api);
    state = "play";
  }

  const api = {
    W, H,
    demo: game.demo,
    part: 0, // how far the screen is between two steps, 0 to 1: draw at x + speed * dt * part for the smoothest motion
    get state() { return state; },
    get steps() { return steps; },
    get time() { return steps * STEP; },
    get score() { return score; },
    set score(value) {
      score = value;
      if (!playsItself) options.onScore?.(Math.floor(value));
    },
    /** The next number from 0 to 1. Math.random would give two players of a duel different games. */
    random: () => random(),
    /** @param {number} count a whole number from 0 to count - 1 */
    roll: (count) => Math.floor(random() * count),
    /** @template T @param {T[]} list @returns {T} */
    pick: (list) => list[Math.floor(random() * list.length)],

    /** Asks the server, in games where it decides. @param {any} move */
    ask: (move) => (options.ask && !playsItself ? options.ask(move) : Promise.resolve(null)),

    /** A tone that slides from one pitch to another. Waves: square, triangle, sawtooth, sine.
     * @param {number} low @param {number} [high] @param {number} [seconds] @param {OscillatorType} [wave] @param {number} [loud] @param {number} [after] */
    sfx(low, high = low, seconds = 0.08, wave = "square", loud = 0.05, after = 0) {
      if (settings.sound === false || playsItself) return;
      audio ??= new AudioContext();
      const tone = audio.createOscillator();
      const volume = audio.createGain();
      const start = audio.currentTime + after;
      tone.type = wave;
      tone.frequency.setValueAtTime(low, start);
      tone.frequency.exponentialRampToValueAtTime(Math.max(20, high), start + seconds);
      volume.gain.setValueAtTime(loud, start);
      volume.gain.exponentialRampToValueAtTime(0.0001, start + seconds);
      tone.connect(volume).connect(audio.destination);
      tone.start(start);
      tone.stop(start + seconds);
    },
    /** A cloud of small squares. @param {number} x @param {number} y @param {string} colour */
    burst(x, y, colour, count = 12, power = 160) {
      for (let i = 0; i < count && bits.length < 240; i++) {
        const angle = Math.random() * TAU;
        const speed = power * (0.3 + Math.random() * 0.7);
        const life = 0.35 + Math.random() * 0.35;
        bits.push({ x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed - power * 0.4, left: life, life, size: 3 + Math.random() * 4, colour });
      }
    },
    /** A word that rises and fades: "+10". @param {number} x @param {number} y @param {string} text */
    float(x, y, text, colour = "#ffffff", big = 18) {
      bits.push({ x, y, vx: 0, vy: -46, left: 0.8, life: 0.8, size: big, colour, text });
    },
    /** @param {number} pixels */
    shake(pixels) { shake = Math.max(shake, pixels); },
    /** Text in the font of the look. @param {CanvasRenderingContext2D} to @param {string | number} text @param {number} x @param {number} y @param {number} big
     * @param {{ colour?: string, align?: CanvasTextAlign, font?: "num" | "display" | "body", shade?: boolean, weight?: number }} [how] */
    text(to, text, x, y, big, { colour = "#ffffff", align = "left", font = "num", shade = false, weight = 700 } = {}) {
      to.font = `${weight} ${big}px ${style.getPropertyValue(`--${font}`) || "sans-serif"}`;
      to.textAlign = align;
      to.textBaseline = "middle";
      if (shade) {
        to.fillStyle = "rgb(0 0 0 / 0.55)";
        to.fillText(String(text), x, y + big * 0.08);
      }
      to.fillStyle = colour;
      to.fillText(String(text), x, y);
    },
    /** The same text broken into lines. Gives back the height it took. @param {CanvasRenderingContext2D} to @param {string} text @param {number} x @param {number} y the middle of the first line
     * @param {number} wide @param {number} big @param {any} [how] */
    lines(to, text, x, y, wide, big, how = {}) {
      api.text(to, "", x, y, big, how);
      const lines = [""];
      for (const word of String(text).split(/\s+/)) {
        const longer = lines[lines.length - 1] ? `${lines[lines.length - 1]} ${word}` : word;
        if (to.measureText(longer).width <= wide || !lines[lines.length - 1]) lines[lines.length - 1] = longer;
        else lines.push(word);
      }
      lines.forEach((line, i) => api.text(to, line, x, y + i * big * 1.25, big, how));
      return lines.length * big * 1.25;
    },
    /** A sprite with its middle at x, y. @param {CanvasRenderingContext2D} to @param {CanvasImageSource & { width: number, height: number }} picture @param {number} x @param {number} y */
    draw(to, picture, x, y, times = 1, angle = 0) {
      to.save();
      to.translate(x, y);
      if (angle) to.rotate(angle);
      to.drawImage(picture, (-picture.width * times) / 2, (-picture.height * times) / 2, picture.width * times, picture.height * times);
      to.restore();
    },

    /** Begins a round. The same seed gives the same round. */
    start(seed = Math.floor(Math.random() * 2 ** 31)) {
      playsItself = false;
      window.Arcade.current = api;
      begin(seed);
      options.onScore?.(0);
      run();
      options.onStart?.();
    },
    pause() {
      if (state !== "play" || playsItself) return;
      state = "pause";
      cancelAnimationFrame(frame);
      audio?.suspend();
      draw();
      options.onPause?.();
    },
    resume() {
      if (state !== "pause") return;
      state = "play";
      held.clear();
      axes();
      audio?.resume();
      run();
      options.onResume?.();
    },
    toggle() { state === "pause" ? api.resume() : api.pause(); },
    /** The game says that the round has ended. */
    over() {
      if (state !== "play" && state !== "pause") return;
      if (playsItself) return begin(Math.floor(Math.random() * 2 ** 31));
      state = "over";
      cancelAnimationFrame(frame);
      draw();
      options.onOver?.(Math.floor(score));
    },
    /** The game plays itself, for the screen of a machine nobody stands at. */
    show() {
      playsItself = true;
      begin(Math.floor(Math.random() * 2 ** 31));
      run();
    },
    /** Time without waiting, for tests. @param {number} seconds @param {Game["demo"]} [act] */
    advance(seconds, act) {
      if (state === "pause") state = "play";
      for (let i = 0; i < seconds * 60 && state === "play"; i++) tick(act);
      cancelAnimationFrame(frame);
      still = state === "play";
      draw();
    },
    destroy() {
      state = "gone";
      cancelAnimationFrame(frame);
      off.forEach((fn) => fn());
      audio?.close();
    },
  };

  game.reset(api);
  window.Arcade = { current: api };
  return api;
}

// Runs before the page's own scripts: counts what the page does per frame, and with `hz` replaces its clock by one the forge moves,
// so that the same moment can be looked at on a screen with 60, 144 or 240 pictures a second. HZ is replaced by a number or null.
(hz => {
  const real = { raf: window.requestAnimationFrame.bind(window), now: performance.now.bind(performance), wait: window.setTimeout.bind(window) };
  const seen = { frames: 0, took: [], sounds: [], errors: 0 };
  Object.defineProperty(window, '__clock', { value: { seen, real, frame: () => new Promise(done => real.raf(() => real.raf(done))) } });

  // What the page plays: the names the kit gives, and the kinds of the browser for everything else.
  window.addEventListener('kit:sound', e => seen.sounds.push(String(e.detail)));
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function () { seen.sounds.push((this.currentSrc || this.src || 'media').split('/').pop()); return play.call(this); };
  const tone = AudioScheduledSourceNode.prototype.start;
  AudioScheduledSourceNode.prototype.start = function (...a) { seen.sounds.push(this instanceof OscillatorNode ? 'tone' : 'noise'); return tone.apply(this, a); };

  const timed = fn => t => {
    const a = real.now();
    try { fn(t); } finally { if (seen.took.push(real.now() - a) > 2000) seen.took.shift(); }
  };
  if (!hz) {
    window.requestAnimationFrame = fn => { seen.frames++; return real.raf(timed(fn)); };
    return;
  }

  // Movements of the style sheet follow the clock of the PC and not this one: on a slow PC they stood somewhere else at every rate. They are over at once.
  const still = new CSSStyleSheet();
  still.replaceSync('*, ::before, ::after { transition: none !important; animation-duration: 1ms !important; animation-delay: 0s !important; animation-iteration-count: 1 !important; }');
  document.adoptedStyleSheets = [still];

  let now = 0, id = 0, next = 1000 / hz, seed = 20; // chance is the same in every run
  const frames = new Map(), timers = new Map(), started = Date.now();
  const later = (fn, ms, every, args) => { timers.set(++id, { at: now + Math.max(1, +ms || 0), fn, every: every && Math.max(1, +ms || 0), args }); return id; };
  performance.now = () => now;
  Date.now = () => started + Math.round(now);
  Math.random = () => { seed = (seed + 0x6D2B79F5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  window.requestAnimationFrame = fn => { seen.frames++; frames.set(++id, timed(fn)); return id; };
  window.cancelAnimationFrame = n => frames.delete(n);
  window.setTimeout = (fn, ms, ...args) => later(fn, ms, 0, args);
  window.setInterval = (fn, ms, ...args) => later(fn, ms, 1, args);
  window.clearTimeout = window.clearInterval = n => { timers.delete(n); };
  const call = fn => { try { fn(); } catch (e) { seen.errors++; console.error(e); } };

  // Moves the page's time forward. Between two frames the promises of the page get their turn, as in the browser.
  window.__clock.run = async ms => {
    const end = now + ms, turn = new MessageChannel();
    while (now < end - 0.001) {
      let due = null;
      for (const t of timers.entries()) if (!due || t[1].at < due[1].at) due = t;
      const at = Math.min(end, next, due ? due[1].at : Infinity);
      now = Math.max(now, at);
      if (due && due[1].at <= now) {
        const [n, t] = due;
        if (t.every) t.at = now + t.every; else timers.delete(n);
        call(() => typeof t.fn === 'function' ? t.fn(...t.args) : 0);
      } else if (next <= now) {
        next += 1000 / hz;
        const list = [...frames.values()];
        frames.clear();
        for (const fn of list) call(() => fn(now));
        await new Promise(done => { turn.port1.onmessage = done; turn.port2.postMessage(0); });
      }
    }
    turn.port1.close();
    return now;
  };
})(HZ);

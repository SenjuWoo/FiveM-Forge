// Short sounds, made by the browser: no files, no licence. sound("success") plays one; settings.sound = false makes the page silent.
// @ts-check
import { settings } from "./nui.js";

/** name: notes as [frequency at the start, at the end, seconds, begins after, wave, loudness]
 * @type {Record<string, [number, number, number, number, OscillatorType, number][]>} */
export const SOUNDS = {
  click: [[620, 520, 0.035, 0, "triangle", 0.05]],
  tick: [[1400, 1300, 0.018, 0, "sine", 0.03]],
  open: [[320, 520, 0.09, 0, "sine", 0.05], [480, 780, 0.1, 0.05, "sine", 0.04]],
  close: [[560, 330, 0.11, 0, "sine", 0.045]],
  success: [[523, 523, 0.09, 0, "triangle", 0.06], [659, 659, 0.09, 0.08, "triangle", 0.06], [784, 784, 0.16, 0.16, "triangle", 0.06]],
  error: [[220, 170, 0.14, 0, "sawtooth", 0.035], [180, 130, 0.18, 0.1, "sawtooth", 0.035]],
  notify: [[880, 880, 0.08, 0, "sine", 0.05], [1175, 1175, 0.18, 0.09, "sine", 0.045]],
  coin: [[988, 988, 0.06, 0, "square", 0.025], [1319, 1319, 0.22, 0.06, "square", 0.022]],
  lock: [[180, 90, 0.05, 0, "square", 0.05], [140, 60, 0.07, 0.06, "square", 0.05]],
};

/** @type {AudioContext | undefined} */
let audio;

/** @param {keyof typeof SOUNDS | string} name */
export function sound(name) {
  if (settings.sound === false || !SOUNDS[name]) return;
  window.dispatchEvent(new CustomEvent("kit:sound", { detail: name })); // `fivemforge ui` listens: {"sound": "success"}
  audio ??= new AudioContext();
  const now = audio.currentTime;
  for (const [from, to, seconds, after, wave, loud] of SOUNDS[name]) {
    const tone = audio.createOscillator();
    const volume = audio.createGain();
    const at = now + after;
    tone.type = wave;
    tone.frequency.setValueAtTime(from, at);
    tone.frequency.exponentialRampToValueAtTime(to, at + seconds);
    volume.gain.setValueAtTime(0.0001, at);
    volume.gain.exponentialRampToValueAtTime(loud, at + 0.006); // from nothing in 6 ms: a hard start crackles
    volume.gain.exponentialRampToValueAtTime(0.0001, at + seconds);
    tone.connect(volume).connect(audio.destination);
    tone.start(at);
    tone.stop(at + seconds + 0.02);
  }
}

// Everything that can be pressed sounds the same, in one place.
document.addEventListener("click", (event) => {
  const button = /** @type {Element} */ (event.target).closest?.("button, [role=button], select, input[type=checkbox]");
  if (button && !button.matches("[data-quiet]")) sound("click");
}, true);

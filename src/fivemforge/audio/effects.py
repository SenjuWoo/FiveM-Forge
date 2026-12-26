"""Steps that change a sound, written as short text: "cut 0.2 1.5", "pitch -3", "lowpass 800", "room hall", "radio", "loop".

`audio edit --do` and the `do` of a sound description use the same words. A sound is a list of floats around -1..1 at one rate.
"""
from __future__ import annotations

import array
import math
import random
import re
from dataclasses import dataclass

from ..util import ForgeError
from .wave import FULL, Sound


@dataclass
class Clip:
    rate: int
    x: list
    loop: bool = False

    @property
    def seconds(self) -> float:
        return len(self.x) / self.rate


def opened(s: Sound) -> Clip:
    return Clip(s.rate, [v / FULL for v in s.data])


def closed(c: Clip, ceiling: float = 0.89) -> Sound:
    """16-bit samples; what is louder than the ceiling (-1 dB) is turned down as a whole, never cut off."""
    top = max((abs(v) for v in c.x), default=0.0)
    k = FULL * (ceiling / top if top > ceiling else 1.0)
    return Sound(c.rate, array.array("h", (round(v * k) for v in c.x)))


# ---- filters ---------------------------------------------------------------------------------------------------------------

def _biquad(kind: str, freq: float, rate: int, q: float = 0.7071) -> tuple:
    w = 2 * math.pi * min(max(freq / rate, 0.0003), 0.49)
    c, a = math.cos(w), math.sin(w) / (2 * q)
    b = {"low": ((1 - c) / 2, 1 - c, (1 - c) / 2), "high": ((1 + c) / 2, -1 - c, (1 + c) / 2), "band": (a, 0.0, -a)}[kind]
    return *(v / (1 + a) for v in b), -2 * c / (1 + a), (1 - a) / (1 + a)


def filtered(x: list, kind: str, freq, rate: int, q: float = 0.7071) -> list:
    """`freq` is one number, or a list of numbers the filter glides through."""
    path = freq if isinstance(freq, (list, tuple)) else [freq]
    z1 = z2 = 0.0
    out = []
    step = 64 if len(path) > 1 else max(len(x), 1)
    for start in range(0, len(x), step):
        b0, b1, b2, a1, a2 = _biquad(kind, along(path, start / max(len(x) - 1, 1)), rate, q)
        for v in x[start:start + step]:
            y = b0 * v + z1
            z1 = b1 * v - a1 * y + z2
            z2 = b2 * v - a2 * y
            out.append(y)
    return out


def along(path: list, t: float) -> float:
    """The value at t (0..1) of numbers that stand at even distances. Frequencies glide by ratio, as the ear hears them."""
    if len(path) == 1:
        return path[0]
    at = min(max(t, 0.0), 1.0) * (len(path) - 1)
    i = min(int(at), len(path) - 2)
    a, b = path[i], path[i + 1]
    return a * (b / a) ** (at - i) if a > 0 and b > 0 else a + (b - a) * (at - i)


# ---- length and pitch ------------------------------------------------------------------------------------------------------

def resampled(x: list, factor: float) -> list:
    """Played `factor` times as fast: shorter and higher."""
    if factor > 1.001:
        x = filtered(x, "low", 0.5 / factor, 1)
    n = max(1, int(len(x) / factor))
    out = []
    for i in range(n):
        at = i * factor
        k = int(at)
        a = x[k]
        out.append(a + (x[min(k + 1, len(x) - 1)] - a) * (at - k))
    return out


def stretched(x: list, factor: float, rate: int) -> list:
    """`factor` times as long at the same pitch: overlapping pieces, each moved a little to where it fits the one before."""
    size, hop = int(rate * 0.04), int(rate * 0.02)
    if len(x) < size * 2 or abs(factor - 1) < 0.005:
        return x[:]
    seek = int(rate * 0.008)
    window = [0.5 - 0.5 * math.cos(2 * math.pi * i / size) for i in range(size)]
    total = int(len(x) * factor)
    out = [0.0] * (total + size)
    at, last = 0, None
    while at < total:
        want = int(at / factor)
        best = want
        if last is not None:
            natural = last + hop  # what would come next without stretching
            piece = x[natural:natural + hop:8]
            score = -1e9
            for start in range(max(0, want - seek), min(len(x) - size, want + seek) + 1, 8):
                fit = sum(a * b for a, b in zip(piece, x[start:start + hop:8]))
                if fit > score:
                    score, best = fit, start
        best = min(max(best, 0), max(len(x) - size, 0))
        for i, w in enumerate(window):
            if best + i < len(x):
                out[at + i] += x[best + i] * w
        last = best
        at += hop
    for i in range(hop):  # the first half window has no partner to add up with
        out[i] += x[i] * (1 - window[i])
    return out[:total]


# ---- space -----------------------------------------------------------------------------------------------------------------

#        seconds until silence, brightness in Hz, share of the room in the sound
ROOMS = {"small": (0.35, 5000, 0.18), "bathroom": (0.9, 7000, 0.35), "hall": (2.4, 4200, 0.35), "garage": (1.6, 3200, 0.32), "tunnel": (3.2, 2600, 0.45), "street": (0.7, 2500, 0.16),
         "car": (0.12, 2200, 0.3)}


def room(x: list, rate: int, name: str, share: float | None = None) -> list:
    seconds, bright, usual = ROOMS[name]
    wet_share = usual if share is None else share
    size = 0.35 if seconds < 0.5 else 0.7 if seconds < 1.2 else 1.0
    x = x + [0.0] * int(rate * seconds)
    wet = [0.0] * len(x)
    for delay in (0.0297, 0.0371, 0.0411, 0.0437):
        n = max(8, int(delay * size * rate))
        back = 10 ** (-3 * n / rate / seconds)
        ring, low, k = [0.0] * n, 0.0, 1 - math.exp(-2 * math.pi * bright / rate)
        for i, v in enumerate(x):
            y = ring[i % n]
            low += (y - low) * k
            ring[i % n] = v + low * back
            wet[i] += y
    for delay in (0.005, 0.0017):
        n = int(delay * rate)
        ring = [0.0] * n
        for i, v in enumerate(wet):
            d = ring[i % n]
            y = d - 0.7 * v
            ring[i % n] = v + 0.7 * y
            wet[i] = y
    dry, wet_gain = 1 - wet_share * 0.5, wet_share * 0.55
    return [a * dry + b * wet_gain for a, b in zip(x, wet)]


def _device(x: list, rate: int, low: float, high: float, drive: float, hiss: float, seed: int = 7) -> list:
    """A small speaker: narrow, distorted, a little noise under what is said."""
    y = filtered(filtered(filtered(filtered(x, "high", low, rate), "high", low, rate), "low", high, rate), "low", high, rate)
    top = max((abs(v) for v in y), default=0.0) or 1.0
    r = random.Random(seed)
    noise = filtered([r.uniform(-1, 1) for _ in y], "band", math.sqrt(low * high), rate)
    return [math.tanh(v / top * drive) / math.tanh(drive) * 0.7 + n * hiss for v, n in zip(y, noise)]


def compressed(x: list, rate: int, amount: float) -> list:
    """Brings quiet and loud parts together; 0 leaves it, 1 presses hard."""
    ratio, floor = 1 + amount * 5, 10 ** ((-14 - 14 * amount) / 20)
    fast, slow, env, out, ahead = math.exp(-1 / (rate * 0.0007)), math.exp(-1 / (rate * 0.08)), 0.0, [], int(rate * 0.003)
    for v, coming in zip(x, x[ahead:] + [0.0] * ahead):  # it sees a blow coming, and has turned down when it lands
        a = abs(coming)
        env = a + (env - a) * (fast if a > env else slow)
        out.append(v * (floor / env) ** (1 - 1 / ratio) if env > floor else v)
    was, now = max((abs(v) for v in x), default=0.0), max((abs(v) for v in out), default=0.0)
    k = was / now if now else 1.0
    return [v * k for v in out]


def seamless(x: list, rate: int, fade: float = 0.15) -> list:
    """The end is laid over the start, so that the sound runs into itself."""
    n = min(int(rate * fade), len(x) // 3)
    if n < 8:
        return x
    head, end, body = x[:n], x[-n:], x[:-n]
    for i in range(n):
        t = (i + 0.5) / n * math.pi / 2
        body[i] = head[i] * math.sin(t) + end[i] * math.cos(t)
    return body


# ---- the steps -------------------------------------------------------------------------------------------------------------

def _cut(c, start, end=None):
    if end is not None and end <= start or start >= c.seconds:
        raise ForgeError(f"cut {start:g} {'' if end is None else f'{end:g}'}: nothing is left of {c.seconds:.2f} s".replace("  ", " "), "both are seconds of the sound, the second one later")
    c.x = c.x[int(start * c.rate):None if end is None else int(end * c.rate)]


def _fade(c, into, out=None):
    n, m = min(int(into * c.rate), len(c.x)), min(int((into if out is None else out) * c.rate), len(c.x))
    for i in range(n):
        c.x[i] *= math.sin(i / n * math.pi / 2)
    for i in range(m):
        c.x[-1 - i] *= math.sin(i / m * math.pi / 2)


def _set(fn):
    def step(c, *args):
        c.x = fn(c, *args)
    return step


def _echo(c, seconds, level=-8.0, times=4):
    d, g = int(seconds * c.rate), 10 ** (level / 20)
    out = c.x + [0.0] * (d * int(times))
    for k in range(1, int(times) + 1):
        for i, v in enumerate(c.x):
            out[i + d * k] += v * g ** k
    return out


def _repeat(c, times, every=None):
    step = len(c.x) if every is None else int(every * c.rate)
    out = [0.0] * (step * (int(times) - 1) + len(c.x))
    for k in range(int(times)):
        for i, v in enumerate(c.x):
            out[k * step + i] += v
    return out


def _tremolo(c, hz, depth=0.6):
    return [v * (1 - depth * (0.5 - 0.5 * math.cos(2 * math.pi * hz * i / c.rate))) for i, v in enumerate(c.x)]


def _pad(c, before, after=0.0):
    return [0.0] * int(before * c.rate) + c.x + [0.0] * int(after * c.rate)


def _loop(c, fade=0.15):
    c.loop = True
    return seamless(c.x, c.rate, fade)


def _drive(c, amount):
    top = max((abs(v) for v in c.x), default=0.0) or 1.0
    k = 1 + amount * 9
    return [math.tanh(v / top * k) / math.tanh(k) * top for v in c.x]


def _muffled(c, amount=0.6):
    f = 1800 * (1 - amount) + 220
    return [v * 0.8 for v in filtered(filtered(c.x, "low", f, c.rate), "low", f, c.rate)]


S, HZ, ANY = (0.0, 120.0), (20.0, 15900.0), (-60.0, 60.0)
# name: (function, limits of its numbers, how many must be there, what it does, example)
STEPS = {
    "cut": (_cut, [S, S], 1, "keep from this second to that second", "cut 0.2 1.5"),
    "fade": (_fade, [S, S], 1, "fade in and out, in seconds", "fade 0.01 0.3"),
    "gain": (_set(lambda c, db: [v * 10 ** (db / 20) for v in c.x]), [ANY], 1, "louder or quieter, in dB; matters when sounds are mixed", "gain -6"),
    "speed": (_set(lambda c, f: resampled(c.x, f)), [(0.1, 10.0)], 1, "faster and higher, like a tape", "speed 1.2"),
    "pitch": (_set(lambda c, n: resampled(stretched(c.x, 2 ** (n / 12), c.rate), 2 ** (n / 12))), [(-24.0, 24.0)], 1, "higher or lower by semitones, same length", "pitch -3"),
    "stretch": (_set(lambda c, f: stretched(c.x, f, c.rate)), [(0.25, 4.0)], 1, "longer or shorter, same pitch", "stretch 1.5"),
    "lowpass": (_set(lambda c, f: filtered(c.x, "low", f, c.rate)), [HZ], 1, "keep what is below: duller", "lowpass 900"),
    "highpass": (_set(lambda c, f: filtered(c.x, "high", f, c.rate)), [HZ], 1, "keep what is above: thinner, no rumble", "highpass 150"),
    "muffled": (_set(_muffled), [(0.0, 1.0)], 0, "behind a door or wall, 0 to 1", "muffled 0.7"),
    "echo": (_set(_echo), [(0.02, 5.0), (-40.0, -1.0), (1.0, 12.0)], 1, "repeats every so many seconds, each quieter by dB, so many times", "echo 0.25 -9 4"),
    "room": (_set(lambda c, name, share=None: room(c.x, c.rate, name, share)), [ROOMS, (0.0, 1.0)], 1, f"the sound of a place: {', '.join(ROOMS)}; and how much of it", "room garage 0.4"),
    "radio": (_set(lambda c: _device(c.x, c.rate, 420, 2900, 3.0, 0.02)), [], 0, "through a handheld radio", "radio"),
    "phone": (_set(lambda c: _device(c.x, c.rate, 320, 3300, 1.4, 0.004)), [], 0, "through a telephone", "phone"),
    "megaphone": (_set(lambda c: _device(c.x, c.rate, 520, 4200, 6.0, 0.008)), [], 0, "through a megaphone", "megaphone"),
    "drive": (_set(_drive), [(0.0, 1.0)], 1, "distortion, 0 to 1", "drive 0.4"),
    "compress": (_set(lambda c, a=0.5: compressed(c.x, c.rate, a)), [(0.0, 1.0)], 0, "quiet parts closer to the loud ones, 0 to 1", "compress 0.5"),
    "tremolo": (_set(_tremolo), [(0.1, 60.0), (0.0, 1.0)], 1, "wavers so often a second, so deep", "tremolo 6 0.5"),
    "repeat": (_set(_repeat), [(1.0, 60.0), (0.01, 30.0)], 1, "play it so many times, one every so many seconds", "repeat 3 0.4"),
    "pad": (_set(_pad), [S, S], 1, "silence before and after, in seconds", "pad 0.2 0.5"),
    "reverse": (_set(lambda c: c.x[::-1]), [], 0, "backwards", "reverse"),
    "loop": (_set(_loop), [(0.02, 5.0)], 0, "make the end run into the start; the file is then called x_loop.wav", "loop"),
}


def parse(text) -> list[tuple[str, list]]:
    """"cut 0 1; fade 0.1" or a list of such steps, checked."""
    if text is not None and not isinstance(text, str) and not (isinstance(text, list) and all(isinstance(t, str) for t in text)):
        raise ForgeError(f"do is {text!r}", 'steps in one text, for example "cut 0 1; fade 0.1", or a list of them')
    parts = [p.strip() for t in ([text] if isinstance(text, str) else text or []) for p in re.split(r"[;\n]", str(t)) if p.strip()]
    out = []
    for p in parts:
        name, *raw = p.replace(",", " ").split()
        known = STEPS.get(name.lower())
        if not known:
            raise ForgeError(f"no step {name!r} for a sound", f"steps: {', '.join(STEPS)}; separate them with ;")
        _, limits, least, what, example = known
        if not least <= len(raw) <= len(limits):
            raise ForgeError(f"{p!r}: {name} takes {least if least == len(limits) else f'{least} to {len(limits)}'} value{'s' if len(limits) != 1 else ''}", f"{what}; for example: {example}")
        args: list = []
        for r, limit in zip(raw, limits):
            if limit is ROOMS:
                if r not in ROOMS:
                    raise ForgeError(f"no room {r!r}", f"rooms: {', '.join(ROOMS)}")
                args.append(r)
                continue
            try:
                v = float(r)
            except ValueError:
                raise ForgeError(f"{p!r}: {r!r} is no number", f"{what}; for example: {example}") from None
            if not limit[0] <= v <= limit[1]:
                raise ForgeError(f"{p!r}: {v:g} is outside {limit[0]:g} to {limit[1]:g}", f"{what}; for example: {example}")
            args.append(v)
        out.append((name.lower(), args))
    return out


def apply(c: Clip, steps, longest: float = 120.0) -> Clip:
    """Changes the clip step by step, in the order given."""
    for name, args in steps if steps and isinstance(steps[0], tuple) else parse(steps):
        STEPS[name][0](c, *args)
        if not c.x:
            raise ForgeError(f"nothing is left after {name}", "check the seconds")
        if c.seconds > longest:
            raise ForgeError(f"{name} makes the sound {c.seconds:.0f} s long", f"{longest:g} s is the most here; longer things belong into NUI", next="fivemforge guide audio#choose")
    return c


def mixed(parts: list[tuple[list, float, float]], rate: int) -> list:
    """[(samples, seconds it starts at, dB)] added up."""
    out = [0.0] * max(int(at * rate) + len(x) for x, at, _ in parts)
    for x, at, db in parts:
        start, g = int(at * rate), 10 ** (db / 20)
        for i, v in enumerate(x):
            out[start + i] += v * g
    return out

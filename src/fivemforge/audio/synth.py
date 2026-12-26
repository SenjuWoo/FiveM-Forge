"""Sounds from a description: layers of noise, tones, struck things, many small grains and a rough voice, each with its own time.

    {"seconds": 1.2, "loop": false, "takes": 3, "do": ["room small"], "layers": [
        {"kind": "hit", "material": "wood", "size": 2.0, "at": [0, 0.24, 0.47]},
        {"kind": "noise", "from": 200, "to": 1200, "seconds": 0.05, "level": -14}]}

The same description and seed give the same samples on every PC. A take differs a little from the next, as steps and knocks do.
"""
from __future__ import annotations

import math
import random
import re
from functools import lru_cache
from pathlib import Path

from ..util import KNOWLEDGE, ForgeError, empty_value, load_json
from . import effects, wave
from .effects import along, filtered
from .wave import RATE, Sound

LONGEST = 60.0

# base Hz of a hand-sized thing, the tones above it, seconds they ring, share of noise, how bright the noise is, seconds the noise lasts
MATERIALS = {
    "wood": (190, (1, 2.13, 3.31, 4.87, 6.6), 0.13, 0.55, 2600, 0.02), "hollow": (165, (1, 1.62, 2.4, 3.9, 5.2), 0.24, 0.4, 1400, 0.03),
    "metal": (820, (1, 1.51, 2.33, 2.94, 4.1, 5.63, 7.2), 0.75, 0.22, 7000, 0.012), "sheet": (240, (1, 1.37, 1.91, 2.63, 3.42, 4.57, 6.13, 8.9), 0.55, 0.4, 5000, 0.04),
    "bell": (640, (0.5, 1, 1.2, 1.5, 2, 2.66, 3.01, 4.1), 2.6, 0.06, 6000, 0.008), "glass": (1750, (1, 2.32, 4.25, 6.63), 0.32, 0.25, 9000, 0.008),
    "ceramic": (1250, (1, 1.83, 2.71, 4.4), 0.11, 0.35, 6500, 0.012), "plastic": (520, (1, 1.9, 3.2, 5.1), 0.045, 0.6, 5200, 0.015),
    "stone": (340, (1, 2.7, 4.6), 0.035, 0.85, 3800, 0.03), "body": (115, (1, 1.55, 2.2), 0.09, 0.7, 700, 0.05), "skin": (260, (1, 2.4), 0.03, 1.0, 5200, 0.035),
    "cloth": (120, (1, 2.1), 0.03, 1.0, 2600, 0.07), "paper": (600, (1, 2.6), 0.012, 1.0, 9000, 0.05), "water": (520, (1, 1.8), 0.06, 0.35, 3200, 0.05),
}
VOWELS = {"a": (800, 1250, 2550), "e": (480, 1900, 2550), "i": (290, 2250, 3000), "o": (480, 850, 2500), "u": (320, 700, 2400), "m": (240, 1000, 2200), "h": (600, 1500, 2700), "r": (420, 1150, 1650),
          "s": (4200, 6500, 8000)}
SHAPES = ("sine", "triangle", "square", "saw")
COLOURS = ("white", "pink", "brown")

# what a layer may say beside its kind
COMMON = {"at": "second it starts, or a list of seconds", "times": "how often", "every": "seconds between two", "loose": "seconds of chance in that", "seconds": "length of one",
          "attack": "seconds until it is loud", "decay": "seconds it takes to die away; left out: all of it", "level": "dB, 0 is full", "vary": "0 to 1: how much one differs from the next",
          "do": "steps as in audio edit", "fades": "loudness 0 to 1 at even distances over its length"}
KINDS = {
    "noise": {"colour": ", ".join(COLOURS), "from": "lowest Hz, or a list it glides through", "to": "highest Hz, or a list"},
    "tone": {"hz": "Hz, or a list it glides through", "shape": ", ".join(SHAPES), "partials": "[[times the pitch, dB], ...] on top", "vibrato": "[times a second, semitones]", "wobble": "0 to 1: unsteady like an old motor"},
    "hit": {"material": ", ".join(MATERIALS), "size": "1 = as big as a hand, 4 = a door", "ring": "times as long as usual", "hard": "0 soft to 1 hard"},
    "grains": {"of": "a layer: the single grain", "a_second": "how many, or a list for more and fewer", "spread": "dB between loud and quiet ones", "pitch": "semitones of chance"},
    "voice": {"says": "vowels it moves through, for example u-a-o; also m h r s", "hz": "pitch, or a list: 110 man, 210 woman", "breath": "0 voice to 1 only air", "size": "1 man, 1.17 woman", "rough": "0 to 1: hoarse"},
    "file": {"file": "a sound file, seen from the description", "from": "second to start at", "to": "second to end at"},
}
LIMITS = (("at", 0, LONGEST), ("times", 1, 400), ("every", 0.005, 60), ("loose", 0, 5), ("seconds", 0.001, LONGEST), ("attack", 0, 60), ("decay", 0, 60), ("level", -80, 12), ("vary", 0, 1), ("fades", 0, 1),
          ("size", 0.05, 40), ("ring", 0.05, 20), ("hard", 0, 1), ("breath", 0, 1), ("rough", 0, 1), ("wobble", 0, 1), ("a_second", 0, 1500), ("spread", 0, 40), ("pitch", 0, 24))
LISTS = {"at", "hz", "from", "to", "a_second", "fades"}


def _number(row: dict, key: str, usual, low: float, high: float, where: str):
    """The value of a key, checked; `usual` when it is not there. Some keys may hold a list."""
    v = row.get(key, usual)
    if v is None:
        return None
    every = v if isinstance(v, list) and key in LISTS else [v]
    if not every or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not low <= x <= high for x in every):
        raise ForgeError(f"{where}: {key} is {v!r}", f"a number from {low:g} to {high:g}" + (", or a list of them" if key in LISTS else ""))
    return v


def _pairs(layer: dict, where: str) -> None:
    for key, example, limits in (("vibrato", [5, 0.3], ((0, 100), (0, 24))), ("partials", [[2, -6], [3, -12]], ((0.1, 60), (-90, 12)))):
        rows = layer.get(key)
        rows = rows if key == "partials" or rows is None else [rows]
        if rows is not None and (not isinstance(rows, list) or any(not isinstance(p, list) or len(p) != 2 or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not low <= x <= high for x, (low, high) in zip(p, limits)) for p in rows)):
            raise ForgeError(f"{where}: {key} is {layer[key]!r}", f"for example {example}")


def check(layer, where: str, inside: bool = False) -> None:
    """Names the first thing in a layer that cannot be meant."""
    if not isinstance(layer, dict) or not isinstance(layer.get("kind"), str) or layer["kind"] not in KINDS:
        raise ForgeError(f"{where}: every layer needs a kind", f"kinds: {', '.join(KINDS)}")
    kind = layer["kind"]
    odd = [k for k in layer if k not in COMMON and k not in KINDS[kind] and k not in ("kind", "note")]
    if odd:
        raise ForgeError(f"{where}: a {kind} layer has no {odd[0]!r}", "it takes " + "; ".join(f"{k}: {v}" for k, v in {**KINDS[kind], **COMMON}.items()))
    for key, low, high in LIMITS:
        _number(layer, key, None, low, high, where)
    _pairs(layer, where)
    for key, choices in (("material", MATERIALS), ("shape", SHAPES), ("colour", COLOURS)):
        if key in layer and (not isinstance(layer[key], str) or layer[key] not in choices):
            raise ForgeError(f"{where}: no {key} {layer[key]!r}", ", ".join(choices))
    if kind == "grains":
        if inside:
            raise ForgeError(f"{where}: grains of grains", "give a plain layer as `of`")
        check(layer.get("of"), where + ".of", True)
    if kind == "voice":
        unknown = [c for c in re.split(r"[-\s]+", str(layer.get("says", "a"))) if c not in VOWELS]
        if unknown:
            raise ForgeError(f"{where}: says {unknown[0]!r}", f"sounds joined by a dash: {', '.join(VOWELS)}; words need a recording")
    effects.parse(layer.get("do"))


# ---- one layer --------------------------------------------------------------------------------------------------------------

def _noise(n: int, colour: str, r: random.Random) -> list:
    if colour == "white":
        return [r.uniform(-1, 1) for _ in range(n)]
    out = []
    if colour == "brown":
        last = 0.0
        for _ in range(n):
            last = (last + 0.02 * r.uniform(-1, 1)) / 1.004
            out.append(last)
        return out
    a = b = c = 0.0
    for _ in range(n):
        w = r.uniform(-1, 1)
        a, b, c = 0.99765 * a + w * 0.0990460, 0.963 * b + w * 0.2965164, 0.57 * c + w * 1.0526913
        out.append(a + b + c + w * 0.1848)
    return out


def _corner(t: float, step: float) -> float:
    """Rounds the edge of a saw or square (PolyBLEP), so that high tones do not whistle."""
    if t < step:
        t /= step
        return t + t - t * t - 1
    if t > 1 - step:
        t = (t - 1) / step
        return t * t + t + t + 1
    return 0.0


def _wave(shape: str, phase: float, step: float) -> float:
    if shape == "sine":
        return math.sin(2 * math.pi * phase)
    if shape == "triangle":
        return 4 * abs(phase - 0.5) - 1
    if shape == "saw":
        return 2 * phase - 1 - _corner(phase, step)
    return (1.0 if phase < 0.5 else -1.0) + _corner(phase, step) - _corner((phase + 0.5) % 1, step)


def _round(path: list) -> list:
    """For a loop: a glide that comes back to where it began."""
    return path + path[:1] if len(path) > 1 and path[0] != path[-1] else path


def _tone(layer: dict, n: int, r: random.Random, up: float, where: str, whole: float | None) -> list:
    path = _number(layer, "hz", 440, 8, 15000, where)
    path = [p * up for p in (path if isinstance(path, list) else [path])]
    turns, depth = layer.get("vibrato", (0, 0))
    wobble, shape, out = layer.get("wobble", 0), layer.get("shape", "sine"), [0.0] * n
    if whole:  # in a loop every tone has to come out even at the end
        path = _round(path)
        turns = round(turns * whole) / whole
    for ratio, db in [(1.0, 0.0), *layer.get("partials", [])]:
        gain, drift, steps = 10 ** (db / 20), 0.0, []
        for i in range(0, n, 32):
            hz = along(path, i / n) * ratio
            if depth:
                hz *= 2 ** (depth / 12 * math.sin(2 * math.pi * turns * i / RATE))
            if wobble:
                drift = drift * 0.98 + r.uniform(-1, 1) * wobble * 0.012
                hz *= 1 + drift
            steps.append(min(hz / RATE, 0.49))
        if whole:
            swings = sum(step * min(32, n - i * 32) for i, step in enumerate(steps))
            steps = [step * max(1, round(swings)) / swings for step in steps]
        phase = 0.0
        for i in range(n):
            step = steps[i >> 5]
            out[i] += _wave(shape, phase, step) * gain
            phase = (phase + step) % 1
    return out


def _hit(layer: dict, r: random.Random, up: float) -> list:
    """A struck thing: its own tones, each dying away, and the short noise of the blow."""
    base, ratios, ring, rough, bright, lasts = MATERIALS[layer.get("material", "wood")]
    size, hard = layer.get("size", 1), layer.get("hard", 0.6)
    base = base / size ** 0.5 * up
    ring, lasts = ring * layer.get("ring", 1) * size ** 0.35, lasts * size ** 0.3
    n = int(min(ring * 1.6 + lasts + 0.02, LONGEST) * RATE)
    out = [0.0] * n
    for k, ratio in enumerate(ratios):
        f = base * ratio * (1 + r.uniform(-0.012, 0.012))
        gain = (0.35 + 0.65 * hard) ** k * r.uniform(0.75, 1.0) / (1 + 0.35 * k)
        if f > RATE * 0.46:
            continue
        back = math.exp(-6.9 / (ring / (1 + 0.45 * k) * RATE))
        a, b, y1, y2 = 2 * back * math.cos(2 * math.pi * f / RATE), back * back, gain * math.sin(2 * math.pi * f / RATE), 0.0
        for i in range(1, n):  # a damped sine, computed from its own last two samples
            out[i] += y1
            y1, y2 = a * y1 - b * y2, y1
    m = min(n, int(lasts * 4 * RATE))
    blow = filtered([r.uniform(-1, 1) * math.exp(-i / (lasts * RATE)) for i in range(m)], "low", bright * (0.4 + 0.8 * hard), RATE)
    for i, v in enumerate(blow):
        out[i] += v * rough * 1.6
    for i in range(min(16, n)):
        out[i] *= i / 16
    return out


def _voice(layer: dict, n: int, r: random.Random, up: float, where: str) -> list:
    """A throat without words: a pulse with air in it, through the hollows of a mouth."""
    path = _number(layer, "hz", 115, 50, 900, where)
    path = [p * up for p in (path if isinstance(path, list) else [path])]
    breath, size, rough = layer.get("breath", 0.15), layer.get("size", 1), layer.get("rough", 0.1)
    says = [VOWELS[c] for c in re.split(r"[-\s]+", str(layer.get("says", "a")))]
    source, phase, hz, uneven = [], 0.0, 0.0, 1.0
    for i in range(n):
        if i % 32 == 0:
            hz = along(path, i / n) * (1 + 0.012 * math.sin(2 * math.pi * 5.2 * i / RATE))
        phase += hz / RATE * uneven
        if phase >= 1:  # no two swings of a throat are the same
            phase -= 1
            uneven = 1 + r.uniform(-1, 1) * (0.008 + rough * 0.22)
        pulse = 0.5 - 0.5 * math.cos(math.pi * phase / 0.42) if phase < 0.42 else math.cos(math.pi / 2 * (phase - 0.42) / 0.12) if phase < 0.54 else 0.0  # opens slowly, shuts at once
        air = r.uniform(-1, 1) * (0.004 + breath * breath * 0.5) * (0.3 + 0.7 * pulse if breath < 0.7 else 1.0)
        source.append((pulse - 0.3) * (1 - breath) + air)
    source = [b - 0.93 * a for a, b in zip([0.0, *source], source)]
    out = [0.0] * n
    for f, narrow, gain in ((0, 5, 1.0), (1, 8, 0.6), (2, 10, 0.28)):
        for i, v in enumerate(filtered(source, "band", [v[f] * size for v in says], RATE, narrow)):
            out[i] += v * gain
    return out


def _peak(x: list, level: float = 1.0) -> list:
    top = max((abs(v) for v in x), default=0.0)
    return [v * level / top for v in x] if top else x


def _shaped(x: list, layer: dict, lasting: bool) -> list:
    """Attack, decay and the loudness over time. Without `decay` a short layer dies away over its whole length, a lasting one stays."""
    n = len(x)
    attack = min(n, int(layer.get("attack", 0.0 if lasting else 0.002) * RATE))
    for i in range(attack):
        x[i] *= i / attack
    if "fades" in layer:
        row = layer["fades"] if isinstance(layer["fades"], list) else [layer["fades"]]
        for i in range(n):
            at = i / max(n - 1, 1) * (len(row) - 1)
            k = min(int(at), len(row) - 1)
            x[i] *= row[k] + (row[min(k + 1, len(row) - 1)] - row[k]) * (at - k)
    if "decay" not in layer and (lasting or "fades" in layer):
        return x
    decay = max(1, min(n, int(layer["decay"] * RATE)) if "decay" in layer else n - attack)
    end = math.exp(-5.5)
    for i in range(decay):
        x[n - decay + i] *= (math.exp(-5.5 * i / decay) - end) / (1 - end)
    return x


def _file(layer: dict, where: str, folder: Path) -> list:
    path = Path(folder) / str(layer.get("file", ""))
    s, _ = wave.read(path)
    x = effects.opened(s).x
    if s.rate != RATE:
        x = effects.resampled(x, s.rate / RATE)
    start, end = _number(layer, "from", 0, 0, 7200, where), _number(layer, "to", None, 0, 7200, where)
    x = x[int(start * RATE):None if end is None else int(end * RATE)]
    if not x:
        raise ForgeError(f"{where}: nothing is left of {path.name}", "from and to are seconds of the file")
    return x


def _one(layer: dict, r: random.Random, where: str, folder: Path, up: float = 1.0, whole: float | None = None) -> list:
    """The layer once, at full level. `whole`: the seconds of a loop it goes through without a beginning and an end."""
    kind = layer["kind"]
    if kind == "hit":
        x = _hit(layer, r, up)
        x = _shaped(x[:int(layer.get("seconds", LONGEST) * RATE)], layer, True)
    elif kind == "file":
        x = _shaped(_file(layer, where, folder), layer, True)
    else:
        n = max(8, int((whole or layer.get("seconds", 0.3)) * RATE))
        over = int(min(0.4, whole / 3) * RATE) if whole and kind != "tone" else 0
        if kind == "noise":
            x = _noise(n + over, layer.get("colour", "white"), r)
            for key, side in (("from", "high"), ("to", "low")):
                f = _number(layer, key, None, 10, 15900, where)
                if f:
                    f = [v * up for v in f] if isinstance(f, list) else f * up
                    f = _round(f) if whole and isinstance(f, list) else f
                    x = filtered(filtered(x, side, f, RATE), side, f, RATE)
        elif kind == "tone":
            x = _tone(layer, n, r, up, where, whole)
        else:
            x = _voice(layer, n + over, r, up, where)
        if over:
            x = effects.seamless(x, RATE, over / RATE)
        x = _shaped(x, layer, bool(whole))
    return _done(_peak(x), layer, bool(whole))


def _done(x: list, row: dict, around: bool) -> list:
    """The steps of a layer or of the whole sound. In a loop they start where they end: it is played twice, and the second time is kept."""
    if not row.get("do"):
        return x
    n, steps = len(x), effects.parse(row["do"])
    if around:
        y = effects.apply(effects.Clip(RATE, x * 2), steps).x
        if len(y) >= 2 * n:
            return y[n:2 * n]
    return effects.apply(effects.Clip(RATE, x), steps).x


def _firm(x: list) -> list:
    """A blow is a needle far above everything else, and a needle leaves no room to turn the rest up. Its tip is rounded, as tape does it,
    until the loudest twentieth of a second is within 12 dB of the peak."""
    x, n = _peak(x), RATE // 20
    power = [sum(v * v for v in x[i:i + n]) / n for i in range(0, max(len(x) - n // 2, 1), n // 2)]
    at = max(range(len(power)), key=lambda i: power[i]) * (n // 2)
    loudest = x[at:at + n]
    for k in (0, 1.2, 1.8, 2.5, 3.4, 4.5):
        if k and sum(math.tanh(v * k) ** 2 for v in loudest) / n / math.tanh(k) ** 2 < 10 ** -1.2 and k < 4.5:
            continue
        if not k and sum(v * v for v in loudest) / n >= 10 ** -1.2:
            return x
        if k:
            return [math.tanh(v * k) for v in x]
    return x


def _ended(x: list) -> list:
    """Without the end nobody hears: 50 dB below the peak."""
    floor = max(abs(v) for v in x) * 0.003
    last = next((i for i in range(len(x) - 1, -1, -1) if abs(x[i]) > floor), 0)
    x = x[:last + RATE // 50]
    n = min(len(x), RATE // 50)
    for i in range(n):
        x[-1 - i] *= i / n
    return x


def _times(layer: dict, r: random.Random) -> list[float]:
    at = layer.get("at", 0)
    at = at if isinstance(at, list) else [at]
    if layer.get("times", 1) > 1:
        at = [a + i * layer.get("every", layer.get("seconds", 0.3)) for a in at for i in range(int(layer["times"]))]
    loose = layer.get("loose", 0)
    return [max(0.0, a + (r.uniform(-loose, loose) if i and loose else 0.0)) for i, a in enumerate(at)]


def _grains(layer: dict, seconds: float, r: random.Random, where: str, folder: Path, loop: bool) -> list:
    """A dozen different grains, thrown at random moments with chance in level and pitch."""
    rate = layer.get("a_second", 20)
    path, spread, pitch = rate if isinstance(rate, list) else [rate], layer.get("spread", 12), layer.get("pitch", 3)
    kinds = [_one(layer["of"], r, where + ".of", folder, 2 ** (r.uniform(-pitch, pitch) / 12)) for _ in range(12)]
    thrown, t = [], 0.0
    while True:
        t += r.expovariate(max(along(path, t / seconds), 0.01))
        if t >= seconds:
            break
        thrown.append((r.choice(kinds), t, -r.uniform(0, spread)))
    return _laid(thrown, int(seconds * RATE)) if loop else effects.mixed(thrown, RATE) if thrown else []


def _laid(parts: list[tuple[list, float, float]], total: int) -> list:
    """Parts on a circle: what rings beyond the end goes on at the start."""
    x = [0.0] * total
    for part, at, db in parts:
        start, gain = int(at * RATE), 10 ** (db / 20)
        for i, v in enumerate(part):
            x[(start + i) % total] += v * gain
    return x


# ---- the whole sound --------------------------------------------------------------------------------------------------------

def render(recipe: dict, seed: int = 1, take: int = 1, folder: Path = Path("."), where: str = "the description") -> Sound:
    layers = recipe.get("layers") if isinstance(recipe, dict) else None
    if not isinstance(layers, list) or not layers:
        raise ForgeError(f"{where}: it has no layers", '{"layers": [{"kind": "hit", "material": "wood"}]}')
    odd = [k for k in recipe if k not in ("name", "about", "words", "seconds", "loop", "takes", "layers", "do", "note")]
    if odd:
        raise ForgeError(f"{where}: it has no {odd[0]!r}", "a sound has seconds, loop, takes, do and layers")
    nothing = empty_value(recipe)
    if nothing:
        raise ForgeError(f"{where}: {nothing} is empty", "leave the key out, or give it a value")
    effects.parse(recipe.get("do"))
    loop = bool(recipe.get("loop"))
    seconds = _number(recipe, "seconds", 4.0 if loop else None, 0.02, LONGEST, where)
    parts = []
    for n, layer in enumerate(layers, 1):
        name = f"{where}, layer {n}"
        check(layer, name)
        r, level, vary = random.Random(f"{seed}/{take}/{n}"), layer.get("level", 0), layer.get("vary", 0.3)
        times = _times(layer, r)
        if layer["kind"] == "grains":
            around = loop and "seconds" not in layer
            x = _grains(layer, seconds if around else layer.get("seconds", seconds or 1.0), r, name, folder, around)
            if x:
                x = _peak(_shaped(x, layer, True))
                x = _peak(_done(x, layer, around))
                parts += [(x, at, level) for at in times]
            continue
        lasting = loop and layer["kind"] in ("noise", "tone", "voice") and not any(k in layer for k in ("seconds", "at", "times"))
        for i, at in enumerate(times):
            same = i == 0 and take == 1
            up = 1.0 if same else 2 ** (r.uniform(-1, 1) * vary * 1.6 / 12)
            parts.append((_peak(_one(layer, r, name, folder, up, seconds if lasting else None)), at, level - (0 if same else r.uniform(0, vary * 5))))
    if not parts:
        raise ForgeError(f"{where}: nothing sounds", "a layer of grains needs a higher a_second")
    if loop:
        x = _done(_laid(parts, int(seconds * RATE)), recipe, True)
    else:
        x = effects.mixed(parts, RATE)
        if seconds:
            x = (x + [0.0] * int(seconds * RATE))[:int(seconds * RATE)]
        x = _done(x, recipe, False)
        if len(x) > LONGEST * RATE:
            raise ForgeError(f"{where}: it lasts {len(x) / RATE:.0f} s", f"{LONGEST:g} s is the most")
    if max(abs(v) for v in x) < 1e-6:
        raise ForgeError(f"{where}: it is silent", "raise level, or widen from and to")
    x = _firm(x)
    return effects.closed(effects.Clip(RATE, _peak(x if loop or seconds else _ended(x), 0.89)))


# ---- ready descriptions -----------------------------------------------------------------------------------------------------

@lru_cache(None)
def library() -> dict[str, dict]:
    return {r["name"]: r for r in load_json(KNOWLEDGE / "data" / "sound_recipes.json")["sounds"]}


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def matching(words: list[str]) -> list[dict]:
    """The ready sounds that fit the words, best first; all of them without words."""
    asked = [w for w in _words(" ".join(words)) if len(w) > 1]

    def rank(r: dict) -> int:
        title, have = set(_words(r["name"])), set(_words(f"{r['about']} {r['words']}"))
        return sum(3 if w in title else 2 if w in have else 1 if len(w) > 3 and any(h.startswith(w[:4]) for h in title | have) else 0 for w in asked)
    if not asked:
        return list(library().values())
    ranked = sorted(((rank(r), r) for r in library().values()), key=lambda x: -x[0])
    return [r for n, r in ranked if n]


def shown(recipe: dict) -> dict:
    """A ready description as a person would write it into a file."""
    return {k: v for k, v in recipe.items() if k not in ("name", "words", "about")}


def load(path: Path) -> list[tuple[str, dict]]:
    """[(name, description)] of a file: one sound, or {"sounds": {name: description}}."""
    try:
        data = load_json(path)
    except ValueError as e:
        raise ForgeError(f"{path.name} is no JSON: {e}", "a complete one to start from: --show", next="fivemforge audio make door-knock --show") from None
    if isinstance(data, dict) and isinstance(data.get("description"), dict):  # the saved answer of --show
        data = data["description"]
    many = data.get("sounds") if isinstance(data, dict) else None
    if isinstance(many, dict) and many:
        return [(name, _whole(name, r)) for name, r in many.items()]
    if not isinstance(data, dict) or "layers" not in data:
        raise ForgeError(f"{path.name} describes no sound", 'an object with "layers", or {"sounds": {"name": {"layers": [...]}}}', next="fivemforge audio make door-knock --show")
    name = str(data.get("name", path.stem))
    return [(name, _whole(name, data))]


def _whole(name: str, recipe) -> dict:
    """What is read before a sound is made: how many takes, how long, and that there is something to make."""
    if not isinstance(recipe, dict) or not (recipe.get("layers") or isinstance(recipe.get("prompt"), str)):
        raise ForgeError(f"{name} describes no sound", 'an object with "layers", or with "prompt" for a local model', next="fivemforge audio make door-knock --show")
    takes, seconds = recipe.get("takes", 1), recipe.get("seconds", 1)
    if isinstance(takes, bool) or not isinstance(takes, int) or not 1 <= takes <= 20:
        raise ForgeError(f"{name}: takes is {takes!r}", "a whole number from 1 to 20")
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ForgeError(f"{name}: seconds is {seconds!r}", "a number")
    return recipe

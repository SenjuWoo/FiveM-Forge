"""A sound for eyes: when it strikes, what it is made of, and a picture with the waveform above its frequencies over time.

    beats(sound)              [{"at", "db"}]: the moments something starts, in seconds
    nature(sound)             brightness, the strongest pitch, how fast it dies away
    picture(path, sounds)     one row per sound; beats are marked in yellow
"""
from __future__ import annotations

import cmath
import math
from functools import lru_cache
from pathlib import Path

from ..maps.canvas import Canvas
from .wave import FULL, Sound

SIZE = 512
LOW, HIGH = 50.0, 14000.0
PAPER, INK, DIM, BEAT = (24, 26, 32), (226, 230, 238), (128, 136, 152), (255, 214, 90)


@lru_cache(None)
def _plan(n: int) -> tuple:
    bits = n.bit_length() - 1
    return ([int(f"{i:0{bits}b}"[::-1], 2) for i in range(n)], [cmath.exp(-2j * math.pi * k / n) for k in range(n // 2)], [0.5 - 0.5 * math.cos(2 * math.pi * i / n) for i in range(n)])


def spectrum(x: list) -> list[float]:
    """Loudness of the frequencies in SIZE samples: SIZE / 2 numbers from 0 Hz upwards."""
    n = len(x)
    order, turns, window = _plan(n)
    a = [x[i] * window[i] + 0j for i in order]
    half = 1
    while half < n:
        step = n // (half * 2)
        for start in range(0, n, half * 2):
            for k in range(half):
                v = a[start + k + half] * turns[k * step]
                u = a[start + k]
                a[start + k], a[start + k + half] = u + v, u - v
        half *= 2
    return [abs(v) * 4 / n for v in a[:n // 2]]


def _levels(s: Sound, step: float = 0.005) -> list[float]:
    """Loudness every 5 ms in dB, over the last 15 ms: a deep tone would tremble otherwise."""
    n = max(1, int(s.rate * step))
    power = [sum(v * v for v in s.data[i:i + n]) / n / FULL / FULL for i in range(0, len(s.data), n)]
    return [10 * math.log10(max(p, sum(power[max(0, i - 2):i + 1]) / 3) + 1e-12) for i, p in enumerate(power)]


def beats(s: Sound, most: int = 24) -> list[dict]:
    """Where something begins: the level climbs by 9 dB within 30 ms and is not far below the loudest moment."""
    level = _levels(s)
    top = max(level)
    out: list[dict] = []
    before = [-120.0] * 6 + level
    i = 0
    while i < len(level):
        if level[i] > top - 26 and level[i] - min(before[i:i + 6]) > 9:
            peak = max(range(i, min(i + 8, len(level))), key=lambda k: level[k])
            out.append({"at": round(i * 0.005, 3), "db": round(level[peak] - top, 1)})
            i = peak + 10  # 50 ms: what follows sooner belongs to the same blow
        else:
            i += 1
    if len(out) > most:
        keep = sorted(sorted(out, key=lambda b: -b["db"])[:most], key=lambda b: b["at"])
        return keep
    return out


def _frames(s: Sound, columns: int) -> list[list[float]]:
    data = [v / FULL for v in s.data]
    data += [0.0] * max(0, SIZE - len(data))
    span = len(data) - SIZE
    return [spectrum(data[int(span * c / max(columns - 1, 1)):][:SIZE]) for c in range(columns)]


def nature(s: Sound) -> dict:
    """What an ear would say first, as numbers."""
    rows = _frames(s, min(40, max(2, len(s.data) // SIZE)))
    total = [sum(r[k] ** 2 for r in rows) for k in range(SIZE // 2)]
    hz = s.rate / SIZE
    power = sum(total) or 1.0
    centre = 2 ** (sum(p * math.log2(max(k, 0.5) * hz) for k, p in enumerate(total)) / power)
    best = max(range(1, SIZE // 2), key=lambda k: total[k])
    flat = math.exp(sum(math.log(p + 1e-15) for p in total[2:]) / (len(total) - 2)) / (power / len(total) + 1e-15)
    level = _levels(s)
    peak = max(range(len(level)), key=lambda i: level[i])
    gone = next((i for i in range(peak, len(level)) if max(level[i:i + 10]) < level[peak] - 20), None)
    return {"middle_hz": round(centre), "strongest_hz": round(best * hz), "kind": "tone" if flat < 0.004 else "noise" if flat > 0.08 else "mixed",
            **({"dies_away_ms": (gone - peak) * 5} if gone is not None else {"dies_away_ms": None})}


def _heat(v: float) -> tuple:
    """Dark blue over violet and orange to white, for 0 to 1."""
    stops = ((0.0, (24, 26, 32)), (0.3, (52, 40, 110)), (0.55, (170, 50, 110)), (0.8, (250, 150, 60)), (1.0, (255, 250, 220)))
    for (a, low), (b, high) in zip(stops, stops[1:]):
        if v <= b:
            t = (v - a) / (b - a)
            return tuple(round(x + (y - x) * t) for x, y in zip(low, high))
    return stops[-1][1]


def picture(path: Path, sounds: list[tuple[str, Sound]], width: int = 860, seconds: float | None = None, marks: list[list[float]] | None = None) -> Path:
    """`seconds`: the same length for all rows, so that they can be compared. `marks`: moments to show instead of the beats."""
    top, high, gap = 44, 96, 26
    row = 16 + top + high + gap
    c = Canvas(width + 60, row * len(sounds) + 8, PAPER)
    px, w3 = c.pixels, c.width * 3
    for n, (name, s) in enumerate(sounds):
        y0, long = n * row + 6, seconds or s.seconds
        wide = max(2, min(width, round(width * s.seconds / long)))
        c.text(50, y0, f"{name}  {s.seconds:.2f} s", INK)
        y0 += 14
        per = len(s.data) / wide
        for x in range(wide):
            part = s.data[int(x * per):max(int(x * per) + 1, int((x + 1) * per))]
            hi, lo = max(part) / FULL, min(part) / FULL
            for y in range(round((1 - hi) * top / 2), round((1 - lo) * top / 2) + 1):
                at = (y0 + min(y, top - 1)) * w3 + (50 + x) * 3
                px[at:at + 3] = bytes((110, 200, 235))
        y0 += top + 2
        cells = max(2, min(wide // 3, 240))
        rows = _frames(s, cells)
        loud = max(max(r) for r in rows) or 1.0
        bins = [min(SIZE // 2 - 1, LOW * (HIGH / LOW) ** ((high - 1 - y) / (high - 1)) / (s.rate / SIZE)) for y in range(high)]
        for k, r in enumerate(rows):
            x1, x2 = 50 + k * wide // cells, 50 + (k + 1) * wide // cells
            for y, b in enumerate(bins):
                i = int(b)
                v = r[i] + (r[min(i + 1, SIZE // 2 - 1)] - r[i]) * (b - i)
                colour = bytes(_heat(max(0.0, min(1.0, 1 + 20 * math.log10(v / loud + 1e-9) / 60))))
                at = (y0 + y) * w3 + x1 * 3
                px[at:at + (x2 - x1) * 3] = colour * (x2 - x1)
        for hz, label in ((100, "100"), (1000, "1k"), (10000, "10k")):
            y = y0 + round((1 - math.log(hz / LOW) / math.log(HIGH / LOW)) * (high - 1))
            c.text(46 - len(label) * 6, y - 3, label, DIM)
        for at in marks[n] if marks else [b["at"] for b in beats(s)]:
            x = 50 + min(wide - 1, round(at / long * width))
            for y in range(y0 - top - 2, y0 + high, 2):
                p = y * w3 + x * 3
                px[p:p + 3] = bytes(BEAT)
        step = next(t for t in (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 60) if long / t <= width / 70)
        for i in range(int(s.seconds / step + 1e-6) + 1):
            c.text(50 + round(i * step / long * width), y0 + high + 4, f"{i * step:g}", DIM)
    c.save(path)
    return path

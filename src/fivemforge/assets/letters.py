"""Letters as outlines: reads a TrueType font of this PC. Only the picture that is drawn with it leaves the forge, never the font.

    font = find("impact")                 # a file, the name of a font, or a list of names of which the first one present is taken
    shapes, width = font.line("OPEN")     # closed outlines, one em high = 1.0, y upwards from the line the letters stand on
"""

from __future__ import annotations

import math
import os
import struct
import sys
from functools import lru_cache
from pathlib import Path

from ..util import ForgeError

FALLBACK = ("arialbd", "arial", "segoeui", "DejaVuSans-Bold", "LiberationSans-Bold", "Arial Bold", "DejaVuSans", "NotoSans-Bold", "NotoSans-Regular",
            "malgunbd", "YuGothB", "msgothic", "msyhbd", "Nirmala", "LeelawUI", "seguisym", "Arial Unicode")


class Font:
    def __init__(self, path: Path):
        self.path, self.raw = Path(path), Path(path).read_bytes()
        try:
            start = struct.unpack(">I", self.raw[12:16])[0] if self.raw[:4] == b"ttcf" else 0
            count = struct.unpack(">H", self.raw[start + 4 : start + 6])[0]
            self.tables = {}
            for i in range(count):
                tag, _, at, size = struct.unpack(">4sIII", self.raw[start + 12 + 16 * i : start + 28 + 16 * i])
                self.tables[tag.decode("latin-1")] = (at, size)
            if "glyf" not in self.tables:
                raise ForgeError(f"{self.path.name} keeps its letters in another way", "use a TrueType font (.ttf), for example --font arial")
            head, hhea = self._table("head"), self._table("hhea")
            self.em = struct.unpack(">H", head[18:20])[0]
            long = struct.unpack(">h", head[50:52])[0]
            glyphs = struct.unpack(">H", self._table("maxp")[4:6])[0]
            self.wide = struct.unpack(">H", hhea[34:36])[0]
            loca = self._table("loca")
            self.places = struct.unpack(f">{glyphs + 1}{'I' if long else 'H'}", loca[: (glyphs + 1) * (4 if long else 2)])
            if not long:
                self.places = [2 * v for v in self.places]
            self.widths, self.shapes = self._table("hmtx"), self._table("glyf")
            self.map = self._characters()
        except (struct.error, IndexError, KeyError) as e:
            raise ForgeError(f"{self.path.name} is no font this can read", "use a TrueType font (.ttf), for example --font arial") from e
        self.tall = self._height()

    def _table(self, name: str) -> bytes:
        at, size = self.tables[name]
        return self.raw[at : at + size]

    def _characters(self) -> dict[int, int]:
        t, best = self._table("cmap"), None
        for i in range(struct.unpack(">H", t[2:4])[0]):
            platform, _, at = struct.unpack(">HHI", t[4 + 8 * i : 12 + 8 * i])
            kind = struct.unpack(">H", t[at : at + 2])[0]
            if platform in (0, 3) and kind in (4, 12) and (best is None or kind > best[0]):
                best = kind, at
        if best is None:
            raise KeyError("cmap")
        kind, at = best
        out = {}
        if kind == 12:
            for i in range(struct.unpack(">I", t[at + 12 : at + 16])[0]):
                a, b, g = struct.unpack(">III", t[at + 16 + 12 * i : at + 28 + 12 * i])
                out.update({c: g + c - a for c in range(a, min(b, a + 70000) + 1)})
            return out
        n = struct.unpack(">H", t[at + 6 : at + 8])[0] // 2
        ends = struct.unpack(f">{n}H", t[at + 14 : at + 14 + 2 * n])
        rest = at + 16 + 2 * n
        starts = struct.unpack(f">{n}H", t[rest : rest + 2 * n])
        shifts = struct.unpack(f">{n}h", t[rest + 2 * n : rest + 4 * n])
        ranges = struct.unpack(f">{n}H", t[rest + 4 * n : rest + 6 * n])
        for i in range(n):
            for c in range(starts[i], ends[i] + 1):
                if c == 0xFFFF:
                    continue
                if ranges[i] == 0:
                    g = c + shifts[i] & 0xFFFF
                else:
                    p = rest + 4 * n + 2 * i + ranges[i] + 2 * (c - starts[i])
                    g = struct.unpack(">H", t[p : p + 2])[0]
                    g = g + shifts[i] & 0xFFFF if g else 0
                if g:
                    out[c] = g
        return out

    def _advance(self, glyph: int) -> int:
        i = min(glyph, self.wide - 1)
        return struct.unpack(">H", self.widths[4 * i : 4 * i + 2])[0]

    def _height(self) -> float:
        """Of a capital letter, in em."""
        shapes, _ = self.line("H") if ord("H") in self.map else ([], 0)
        return max((y for s in shapes for _, y in s), default=0.7)

    def missing(self, text: str) -> list[str]:
        return sorted({c for c in text if not c.isspace() and ord(c) not in self.map})

    def line(self, text: str, gap: float = 0.0) -> tuple[list, float]:
        """gap: extra space between letters, in em."""
        out, x = [], 0.0
        for c in text:
            g = self.map.get(ord(c))
            if g is None:
                g = self.map.get(32, 0)
            out += [[(x + px / self.em, py / self.em) for px, py in shape] for shape in self._outline(g)]
            x += self._advance(g) / self.em + gap
        return out, max(0.0, x - gap)

    def _outline(self, glyph: int, deep: int = 0) -> list[list[tuple]]:
        if not 0 <= glyph < len(self.places) - 1 or self.places[glyph] == self.places[glyph + 1] or deep > 5:
            return []
        d = self.shapes[self.places[glyph] : self.places[glyph + 1]]
        contours = struct.unpack(">h", d[:2])[0]
        return self._joined(d, deep) if contours < 0 else self._plain(d, contours)

    def _joined(self, d: bytes, deep: int) -> list:
        """A letter made of others, as most with an accent are."""
        out, p, more = [], 10, True
        while more:
            flags, glyph = struct.unpack(">HH", d[p : p + 4])
            p += 4
            size = 4 if flags & 1 else 2
            dx, dy = struct.unpack(">hh" if flags & 1 else ">bb", d[p : p + size])
            p += size
            a, b, c, e = 1.0, 0.0, 0.0, 1.0
            count = 1 if flags & 8 else 2 if flags & 64 else 4 if flags & 128 else 0
            v = [x / 16384 for x in struct.unpack(f">{count}h", d[p : p + 2 * count])]
            p += 2 * count
            if count == 1:
                a = e = v[0]
            elif count == 2:
                a, e = v
            elif count == 4:
                a, b, c, e = v
            if not flags & 2:
                dx = dy = 0  # placed by matching points: rare, and nearly always at 0
            out += [[(x * a + y * c + dx, x * b + y * e + dy) for x, y in s] for s in self._outline(glyph, deep + 1)]
            more = bool(flags & 32)
        return out

    @staticmethod
    def _plain(d: bytes, contours: int) -> list:
        ends = struct.unpack(f">{contours}H", d[10 : 10 + 2 * contours])
        if not ends:
            return []
        p = 10 + 2 * contours
        p += 2 + struct.unpack(">H", d[p : p + 2])[0]
        flags: list[int] = []
        while len(flags) <= ends[-1]:
            f = d[p]
            p += 1
            flags.append(f)
            if f & 8:
                flags += [f] * d[p]
                p += 1

        def axis(short: int, same: int) -> list[int]:
            nonlocal p
            out, v = [], 0
            for f in flags[: ends[-1] + 1]:
                if f & short:
                    v += d[p] if f & same else -d[p]
                    p += 1
                elif not f & same:
                    v += struct.unpack(">h", d[p : p + 2])[0]
                    p += 2
                out.append(v)
            return out

        xs, ys = axis(2, 16), axis(4, 32)
        out, start = [], 0
        for end in ends:
            points = [(xs[i], ys[i], flags[i] & 1) for i in range(start, end + 1)]
            start = end + 1
            if len(points) > 2:
                out.append(_curves(points))
        return out


def _curves(points: list) -> list[tuple]:
    """On and off points of quadratic curves into short straight lines."""
    full = []
    for i, (x, y, on) in enumerate(points):
        px, py, was = points[i - 1]
        if not on and not was:
            full.append(((x + px) / 2, (y + py) / 2, 1))
        full.append((x, y, on))
    first = next((i for i, p in enumerate(full) if p[2]), 0)
    full = [*full[first:], *full[:first], full[first]]
    out, i = [full[0][:2]], 1
    while i < len(full):
        x, y, on = full[i]
        if on or i + 1 >= len(full):
            out.append((x, y))
            i += 1
            continue
        (ax, ay), (bx, by) = out[-1], full[i + 1][:2]
        for k in range(1, 9):
            t = k / 8
            out.append(((1 - t) ** 2 * ax + 2 * t * (1 - t) * x + t * t * bx, (1 - t) ** 2 * ay + 2 * t * (1 - t) * y + t * t * by))
        i += 2
    return out


# ---- which fonts there are ----------------------------------------------------------------------------------------------------------


def _folders() -> list[Path]:
    own = Path.home()
    if sys.platform == "win32":
        return [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path(os.environ.get("LOCALAPPDATA", own)) / "Microsoft" / "Windows" / "Fonts"]
    if sys.platform == "darwin":
        return [own / "Library/Fonts", Path("/Library/Fonts"), Path("/System/Library/Fonts"), Path("/System/Library/Fonts/Supplemental")]
    return [own / ".fonts", own / ".local/share/fonts", Path("/usr/share/fonts"), Path("/usr/local/share/fonts")]


@lru_cache(maxsize=1)
def installed() -> dict[str, Path]:
    out: dict[str, Path] = {}
    for folder in _folders():
        if folder.is_dir():
            for f in sorted(folder.rglob("*.tt[fc]")):
                out.setdefault(_plain(f.stem), f)
    return out


def _plain(name: str) -> str:
    return "".join(c for c in name.lower() if c.isalnum())


def find(wanted, text: str = "") -> Font:
    """The first of the wanted fonts that is here and has every letter of the text; then the usual ones."""
    if isinstance(wanted, (str, Path)) and Path(wanted).suffix.lower() in (".ttf", ".ttc", ".otf", ".woff", ".woff2"):
        if not Path(wanted).is_file():
            raise ForgeError(f"no font {wanted}", "the path of a .ttf file, or the name of an installed font")
        font = Font(Path(wanted))
        if font.missing(text):
            raise ForgeError(f"{Path(wanted).name} has no {' '.join(font.missing(text)[:12])}", "another font, or other letters")
        return font
    have, asked = installed(), [wanted] if isinstance(wanted, str) else list(wanted)
    if isinstance(wanted, str) and _plain(wanted) not in have:
        near = [n for n in have if _plain(wanted)[:4] and n.startswith(_plain(wanted)[:4])]
        raise ForgeError(f"no font {wanted} on this PC", "there are: " + ", ".join(sorted(near or have)[:24]) + "; or the path of a .ttf file")
    lacks: set = set()
    for name in [*asked, *FALLBACK]:
        path = have.get(_plain(name))
        if not path:
            continue
        try:
            font = Font(path)
        except ForgeError:
            continue
        gone = font.missing(text)
        if not gone:
            return font
        if isinstance(wanted, str) and name == wanted:
            raise ForgeError(f"the font {wanted} has no {' '.join(gone[:12])}", "another --font, or leave it out and the forge looks for one")
        lacks = set(gone)
    raise ForgeError("no font on this PC has " + (" ".join(sorted(lacks)[:12]) if lacks else "been found"), "give one: --font <file.ttf>")


def arched(font: Font, text: str, radius: float, size: float, top: bool, gap: float = 0.04) -> list:
    """Letters around a circle, reading left to right, above or below its middle; y upwards."""
    width = font.line(text, gap)[1] * size
    out, x = [], -width / 2
    for c in text:
        shapes, w = font.line(c)
        a = (x + w * size / 2) / radius
        turn = -a if top else a
        s, k = math.sin(turn), math.cos(turn)
        for shape in shapes:
            row = []
            for px, py in shape:
                px, py = (px - w / 2) * size, py * size + (radius if top else -radius)
                row.append((px * k - py * s, px * s + py * k))
            out.append(row)
        x += (w + gap) * size
    return out

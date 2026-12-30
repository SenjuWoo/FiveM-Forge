"""Signs, posters, logos, graffiti, camouflage and wear out of words, without a picture library.

    picture, notes = sign("OPEN", "24 hours", style="neon", size=(1024, 512), colours=["#ff2d6f"])
    worn = wear(picture, 0.4, seed=1)

A shape is a list of closed outlines in pixels, y downwards. `mask` turns shapes into one byte of coverage per pixel, and `lay` paints a colour
through a mask. Everything else is made of these two.
"""

from __future__ import annotations

import math
import random
from array import array
from itertools import accumulate

from ..clothing.images import Image, blank, parse_colour
from ..util import ForgeError
from . import letters

STYLES = {
    "shop": "a board with a border, for a shop or an office",
    "neon": "glowing letters on black",
    "street": "a street sign: round corners, white line",
    "warning": "yellow and black, stripes above and below",
    "poster": "big letters under a picture",
    "graffiti": "sprayed letters with an outline and drips, transparent around them",
    "logo": "a round badge, the words run around it",
    "stencil": "one flat colour, transparent around it: crates, walls, vehicles",
}
FONTS = {
    "shop": ("georgiab", "arialbd"),
    "neon": ("segoescb", "comicbd", "arialbd"),
    "street": ("bahnschrift", "arialbd"),
    "warning": ("impact", "arialbd"),
    "poster": ("impact", "arialbd"),
    "graffiti": ("comicz", "comicbd", "segoescb", "impact"),
    "logo": ("arialbd",),
    "stencil": ("stencil", "impact", "arialbd"),
}
# background, letters, extra
COLOURS = {
    "shop": ("#17372b", "#f3e6c4", "#c9a24a"),
    "neon": ("#07070a", "#ff2d6f", "#29d3ff"),
    "street": ("#0b6b3a", "#ffffff", "#ffffff"),
    "warning": ("#f6c515", "#111111", "#111111"),
    "poster": ("#b3261e", "#fff4dc", "#1a1a1a"),
    "graffiti": ("#0d0d12", "#24c6dc", "#ff3d81"),
    "logo": ("#14181f", "#f2f2f2", "#d4a017"),
    "stencil": ("#000000", "#f2f2f2", "#f2f2f2"),
}
CLEAR = {"graffiti", "stencil", "logo"}  # transparent around the design


# ---- masks ------------------------------------------------------------------------------------------------------------------------


def mask(shapes: list, width: int, height: int) -> bytearray:
    """How much of each pixel is inside (0 to 255); overlapping parts of a letter count once, holes run the other way round."""
    out, fine = bytearray(width * height), 4
    edges: dict[int, list] = {}
    for shape in shapes:
        for (x1, y1), (x2, y2) in zip(shape, [*shape[1:], shape[0]]):
            y1, y2 = y1 * fine, y2 * fine
            if y1 == y2:
                continue
            way, slope = (1, (x2 - x1) / (y2 - y1)) if y1 < y2 else (-1, (x2 - x1) / (y2 - y1))
            low, high = (y1, y2) if y1 < y2 else (y2, y1)
            for row in range(max(0, math.ceil(low - 0.5)), min(height * fine, math.ceil(high - 0.5))):
                edges.setdefault(row, []).append((x1 + (row + 0.5 - y1) * slope, way))
    lines: dict[int, array] = {}
    for row, cuts in edges.items():
        cuts.sort()
        line = lines.setdefault(row // fine, array("f", bytes(4 * (width + 2))))
        inside, start = 0, 0.0
        for x, way in cuts:
            if inside == 0:
                start = x
            inside += way
            if inside == 0:
                _span(line, start, x, width)
    for y, line in lines.items():
        full = 255 / fine
        out[y * width : (y + 1) * width] = bytes(min(255, max(0, round(v * full))) for v in list(accumulate(line))[:width])
    return out


def _span(line: array, a: float, b: float, width: int) -> None:
    """Add a covered stretch as differences, which are summed up at the end."""
    a, b = min(max(a, 0.0), width), min(max(b, 0.0), width)
    for x, sign in ((a, 1.0), (b, -1.0)):
        i = int(x)
        part = x - i
        line[i] += sign * (1 - part)
        line[i + 1] += sign * part


def blurred(m: bytes, width: int, height: int, radius: float) -> bytearray:
    """Three box blurs, which look like a soft one."""
    r = max(1, round(radius / 1.7))
    data = bytes(m)
    for _ in range(3):
        data = _box(_box(data, width, height, r), height, width, r)
    return bytearray(data)


def _box(data: bytes, width: int, height: int, r: int) -> bytes:
    """One pass along the rows; the answer is turned by a quarter, so two passes make a picture again."""
    n = 2 * r + 1
    rows = []
    for y in range(height):
        row = bytes(r + 1) + data[y * width : (y + 1) * width] + bytes(r)
        total = list(accumulate(row))
        rows.append(bytes([(b - a) // n for a, b in zip(total, total[n:])]))
    out = bytearray(width * height)
    for y, row in enumerate(rows):
        out[y::height] = row
    return bytes(out)


def grown(m: bytes, width: int, height: int, pixels: float) -> bytearray:
    """The shape with a rim around it."""
    soft = blurred(m, width, height, pixels * 1.5)
    table = bytes(min(255, max(0, round((v - 14) * 9))) for v in range(256))
    return bytearray(max(a, b) for a, b in zip(m, soft.translate(table)))


def lay(img: Image, m: bytes, colour, strength: float = 1.0) -> None:
    """Paint a colour, or a list with one colour per row, through a mask. Transparent ground becomes visible."""
    if strength < 1:
        m = bytes(m).translate(bytes(round(v * strength) for v in range(256)))
    ground = img.data[3::4]
    solid = min(ground) == 255
    for k in range(3):
        old = img.data[k::4]
        if isinstance(colour, list):
            new = bytearray()
            for y, c in enumerate(colour):
                new += bytes([c[k]]) * img.width
        else:
            new = bytes([colour[k]]) * len(old)
        if solid:
            img.data[k::4] = bytes([o + (n - o) * a // 255 for o, n, a in zip(old, new, m)])
        else:  # what lies under a transparent pixel has no colour of its own
            img.data[k::4] = bytes([(n * a * 255 + o * g * (255 - a)) // max(a * 255 + g * (255 - a), 1) for o, n, a, g in zip(old, new, m, ground)])
    if not solid:
        img.data[3::4] = bytes([a + g * (255 - a) // 255 for a, g in zip(m, ground)])


def over(img: Image, top: Image, x: int, y: int) -> None:
    """Lay a picture on another one, with its transparency."""
    for row in range(max(0, -y), min(top.height, img.height - y)):
        for column in range(max(0, -x), min(top.width, img.width - x)):
            i, j = (row * top.width + column) * 4, ((row + y) * img.width + column + x) * 4
            a = top.data[i + 3]
            if a:
                g = img.data[j + 3]
                full = a * 255 + g * (255 - a)
                for k in range(3):
                    img.data[j + k] = (top.data[i + k] * a * 255 + img.data[j + k] * g * (255 - a)) // full
                img.data[j + 3] = full // 255


# ---- shapes -----------------------------------------------------------------------------------------------------------------------


def box(x1: float, y1: float, x2: float, y2: float, corner: float = 0.0) -> list:
    if corner <= 0:
        return [[(x1, y1), (x2, y1), (x2, y2), (x1, y2)]]
    row = []
    for cx, cy, start in ((x2 - corner, y1 + corner, -90), (x2 - corner, y2 - corner, 0), (x1 + corner, y2 - corner, 90), (x1 + corner, y1 + corner, 180)):
        row += [(cx + corner * math.cos(math.radians(start + 11.25 * i)), cy + corner * math.sin(math.radians(start + 11.25 * i))) for i in range(9)]
    return [row]


def ring(outer: list, inner: list) -> list:
    """The outer shape without the inner one."""
    return [*outer, *(shape[::-1] for shape in inner)]


def disc(x: float, y: float, r: float) -> list:
    return [[(x + r * math.cos(math.pi * i / 48), y + r * math.sin(math.pi * i / 48)) for i in range(96)]]


def star(x: float, y: float, r: float, points: int = 5) -> list:
    return [[(x + (r if i % 2 == 0 else r * 0.42) * math.sin(math.pi * i / points), y - (r if i % 2 == 0 else r * 0.42) * math.cos(math.pi * i / points))
             for i in range(2 * points)]]


def _lines(font, text: str, width: float, height: float, most: int) -> tuple[list[str], float]:
    """The breaks that let the letters be as large as possible, and their size."""
    words, best = text.split(), ([text], 0.0)
    given = [x.strip() for x in text.split("|")]
    options = [given] if len(given) > 1 else []
    for count in range(1, min(most, len(words)) + 1) if not options else ():
        rows, left, total = [], list(words), sum(len(w) + 1 for w in words)
        for n in range(count, 0, -1):
            row = [left.pop(0)] if left else []
            while left and len(left) > n - 1 and (n == 1 or sum(len(w) + 1 for w in row) + len(left[0]) / 2 < total / count):
                row.append(left.pop(0))
            rows.append(" ".join(row))
        options.append(rows)
    for rows in options:
        wide = max((font.line(r)[1] for r in rows), default=1) or 1
        size = min(width / wide, height / (font.tall * (1 + 1.45 * (len(rows) - 1))))
        if size > best[1]:
            best = rows, size
    return best


def written(font, rows: list[str], size: float, x: float, y: float, slant: float = 0.0, jump: list | None = None) -> list:
    """Rows of letters around the middle (x, y)."""
    high = font.tall * size
    top = y - (high + 1.45 * high * (len(rows) - 1)) / 2
    out = []
    for n, row in enumerate(rows):
        shapes, wide = font.line(row)
        foot = top + high + 1.45 * high * n
        for shape in shapes:
            shift = jump[int(min(p[0] for p in shape) * 1.7) % len(jump)] * size if jump else 0
            out.append([(x + (px - wide / 2 + py * slant) * size, foot - py * size + shift) for px, py in shape])
    return out


# ---- styles -----------------------------------------------------------------------------------------------------------------------


def sign(text: str, small: str = "", style: str = "shop", size: tuple = (1024, 512), colours=(), font="", picture: Image | None = None,
         seed: int = 1) -> tuple[Image, dict]:
    if style not in STYLES:
        raise ForgeError(f"no style {style}", "one of " + ", ".join(STYLES))
    text, small = " ".join(text.split()), " ".join(small.split())
    if not text or len(text) > 200:
        raise ForgeError("no words to draw" if not text else f"{len(text)} letters do not fit on a sign", 'the words in quotes, for example "OPEN 24 HOURS"; | begins a new line')
    w, h = size
    if not (32 <= w <= 4096 and 32 <= h <= 4096):
        raise ForgeError(f"--size {w}x{h}", "32 to 4096 pixels a side; powers of two such as 1024x512")
    back, front, extra = (parse_colour(c) for c in [*colours[:3], *COLOURS[style][len(colours[:3]) :]])
    if style in ("graffiti", "stencil", "neon") and len(colours) == 1:  # one colour is meant for the letters
        back, front = parse_colour(COLOURS[style][0]), parse_colour(colours[0])
    face = letters.find(font or FONTS[style], text.replace("|", " ") + small)
    img = blank(w, h, (*back, 0 if style in CLEAR else 255))
    said = {"font": face.path.stem, "transparent": style in CLEAR}
    {"shop": _shop, "neon": _neon, "street": _street, "warning": _warning, "poster": _poster, "graffiti": _graffiti, "logo": _logo,
     "stencil": _stencil}[style](img, face, text, small, (back, front, extra), picture, random.Random(seed))
    return img, said


def _words(img: Image, font, text: str, small: str, area: tuple, most: int = 3) -> tuple[list, list, float]:
    """Large and small words inside (x1, y1, x2, y2): their shapes and the size of the large ones."""
    x1, y1, x2, y2 = area
    split = y1 + (y2 - y1) * (0.68 if small else 1.0)
    rows, size = _lines(font, text, x2 - x1, split - y1, most)
    big = written(font, rows, size, (x1 + x2) / 2, (y1 + split) / 2)
    if not small:
        return big, [], size
    rows, tiny = _lines(font, small, x2 - x1, (y2 - split) * 0.75, 2)
    return big, written(font, rows, min(tiny, size * 0.5), (x1 + x2) / 2, (split + y2) / 2 + (y2 - split) * 0.08), size


def _beside(img: Image, picture: Image | None, area: tuple) -> tuple:
    """A picture on the left, as high as the area; what is left for the words."""
    if picture is None:
        return area
    x1, y1, x2, y2 = area
    k = min((y2 - y1) / picture.height, (x2 - x1) * 0.4 / picture.width)
    small = resized(picture, max(1, round(picture.width * k)), max(1, round(picture.height * k)))
    over(img, small, round(x1), round((y1 + y2 - small.height) / 2))
    return x1 + small.width + (y2 - y1) * 0.12, y1, x2, y2


def _shop(img, font, text, small, colours, picture, _):
    back, front, extra = colours
    w, h, m = img.width, img.height, min(img.width, img.height) * 0.06
    lay(img, mask(box(0, 0, w, h), w, h), [tuple(round(c * (1.12 - 0.3 * y / h)) if c * 1.12 < 255 else c for c in back) for y in range(h)])
    lay(img, mask(ring(box(m, m, w - m, h - m, m), box(m * 1.25, m * 1.25, w - m * 1.25, h - m * 1.25, m * 0.8)), w, h), extra)
    area = _beside(img, picture, (m * 2.6, m * 2.8, w - m * 2.6, h - m * 2.4))
    big, tiny, size = _words(img, font, text, small, area)
    shape = mask(big, w, h)
    down = max(1, round(size * 0.02))
    lay(img, bytes(down * w) + bytes(shape[: (h - down) * w]), (0, 0, 0), 0.45)
    lay(img, shape, front)
    if tiny:
        lay(img, mask(tiny, w, h), extra)


def _neon(img, font, text, small, colours, picture, _):
    _, front, extra = colours
    w, h = img.width, img.height
    m = min(w, h) * 0.12
    big, tiny, size = _words(img, font, text, small, _beside(img, picture, (m, m, w - m, h - m)))
    for shapes, colour in ((big, front), (tiny, extra)):
        if not shapes:
            continue
        core = mask(shapes, w, h)
        for radius, strength in ((min(size * 0.3, h * 0.1), 0.6), (min(size * 0.09, h * 0.035), 0.85)):
            soft = blurred(core, w, h, max(2, radius))
            top = max(soft) or 1
            lay(img, soft.translate(bytes(min(255, round(255 * (min(v, top) / top) ** 1.5)) for v in range(256))), colour, strength)
        lay(img, core, colour)
        lay(img, bytes(max(0, min(255, (v - 150) * 4)) for v in blurred(core, w, h, max(1, size * 0.018))), tuple(c + (255 - c) * 4 // 5 for c in colour))


def _street(img, font, text, small, colours, picture, _):
    back, front, extra = colours
    w, h = img.width, img.height
    m = min(w, h) * 0.04
    lay(img, mask(ring(box(m, m, w - m, h - m, m * 2.6), box(1.7 * m, 1.7 * m, w - 1.7 * m, h - 1.7 * m, m * 2)), w, h), extra)
    big, tiny, _ = _words(img, font, text, small, _beside(img, picture, (m * 4, m * 4, w - m * 4, h - m * 4)), 2)
    lay(img, mask(big, w, h), front)
    lay(img, mask(tiny, w, h), front)


def _warning(img, font, text, small, colours, picture, _):
    back, front, extra = colours
    w, h = img.width, img.height
    band, step = h * 0.13, h * 0.17
    stripes = []
    for y in (0, h - band):
        x = -band
        while x < w + band:
            stripes.append([(x + band, y), (x + band + step / 2, y), (x + step / 2, y + band), (x, y + band)])
            x += step
    lay(img, mask(stripes, w, h), extra)
    m = min(w, h) * 0.07
    big, tiny, _ = _words(img, font, text, small, _beside(img, picture, (m, band + m, w - m, h - band - m)))
    lay(img, mask(big, w, h), front)
    lay(img, mask(tiny, w, h), front)


def _poster(img, font, text, small, colours, picture, dice):
    back, front, extra = colours
    w, h = img.width, img.height
    lay(img, mask(box(0, 0, w, h), w, h), [tuple(round(a + (b * 0.35 - a) * max(0, y / h - 0.35) * 1.4) for a, b in zip(back, extra)) for y in range(h)])
    m = min(w, h) * 0.07
    split = h * (0.6 if h >= w else 0.45)
    if picture is not None:
        k = min((w - 2 * m) / picture.width, (split - m) / picture.height)
        small_one = resized(picture, max(1, round(picture.width * k)), max(1, round(picture.height * k)))
        over(img, small_one, (w - small_one.width) // 2, round(m + (split - m - small_one.height) / 2))
    else:  # rays, so that the space above the words is no hole
        far = math.hypot(w, h)
        rays = [[(w / 2, split), (w / 2 + far * math.cos(a), split + far * math.sin(a)), (w / 2 + far * math.cos(a + 0.09), split + far * math.sin(a + 0.09))]
                for a in (math.pi + math.pi * i / 17 for i in range(17))]
        lay(img, mask(rays, w, h), front, 0.22)
        lay(img, mask(disc(w / 2, split, min(w, h) * 0.24), w, h), front, 0.9)
        lay(img, mask(star(w / 2, split - min(w, h) * 0.02, min(w, h) * 0.17), w, h), back)
        lay(img, mask(box(0, split + m * 0.2, w, h), w, h), [tuple(round(a * 0.75) for a in back)] * h, 0.85)
    big, tiny, size = _words(img, font, text, small, (m, split + m * 0.8, w - m, h - m))
    shape = mask(big, w, h)
    lay(img, grown(shape, w, h, max(2, size * 0.03)), extra, 0.9)
    lay(img, shape, front)
    lay(img, mask(tiny, w, h), front)


def _graffiti(img, font, text, small, colours, picture, dice):
    dark, front, extra = colours
    w, h = img.width, img.height
    m = min(w, h) * 0.13
    rows, size = _lines(font, text, (w - 2 * m) * 0.93, (h - 2 * m) * (0.75 if small else 0.88), 2)
    jump = [dice.uniform(-0.05, 0.05) for _ in range(7)]
    big = written(font, rows, size, w / 2 - size * 0.05, h * (0.42 if small else 0.48), 0.16, jump)
    core = grown(mask(big, w, h), w, h, size * 0.02)
    drips = []
    for shape in dice.sample(big, min(len(big), max(3, len(big) // 2))):
        x, y = max(shape, key=lambda p: p[1])
        wide = size * dice.uniform(0.010, 0.018)
        long = min(size * dice.uniform(0.12, 0.42), h - y - 2 * wide - 2)
        if long > 0:
            drips += [*box(x - wide, y - size * 0.05, x + wide, y + long), *disc(x, y + long, wide * 1.6)]
    rim = grown(core, w, h, size * 0.055)
    lay(img, blurred(rim, w, h, size * 0.05), extra, 0.55)  # the mist of the can
    lay(img, rim, dark)
    lay(img, mask(drips, w, h), dark)
    top, foot = min(p[1] for s in big for p in s), max(p[1] for s in big for p in s)
    lay(img, core, [tuple(round(a + (b - a) * min(1, max(0, (y - top) / (foot - top)))) for a, b in zip(front, extra)) for y in range(h)])
    up = max(1, round(size * 0.035))
    shine = bytearray(max(0, a - b) for a, b in zip(core, bytes(up * w) + bytes(core[: (h - up) * w])))
    lay(img, shine, (255, 255, 255), 0.55)
    if small:
        rows, tiny = _lines(font, small, w * 0.5, h * 0.13, 1)
        lay(img, mask(written(font, rows, tiny, w * 0.62, h * 0.88, 0.16), w, h), extra)


def _logo(img, font, text, small, colours, picture, _):
    back, front, extra = colours
    w, h = img.width, img.height
    x, y, r = w / 2, h / 2, min(w, h) * 0.48
    lay(img, mask(disc(x, y, r), w, h), extra)
    lay(img, mask(disc(x, y, r * 0.965), w, h), back)
    lay(img, mask(ring(disc(x, y, r * 0.66), disc(x, y, r * 0.635)), w, h), extra)
    tall = r * 0.17 / font.tall

    def around(words, top):
        limit = math.pi * (0.95 if small else 1.5) * r * 0.72
        size = min(tall, limit / max(font.line(words, 0.06)[1], 0.01))
        middle = r * 0.81 - font.tall * size / 2 if top else r * 0.81 + font.tall * size / 2
        return [[(x + px, y - py) for px, py in s] for s in letters.arched(font, words, middle, size, top, 0.06)]

    lay(img, mask(around(text.replace("|", " "), True), w, h), front)
    if small:
        lay(img, mask(around(small, False), w, h), front)
        lay(img, mask([*star(x - r * 0.81, y, r * 0.07), *star(x + r * 0.81, y, r * 0.07)], w, h), extra)
    if picture is not None:
        k = r * 0.86 / max(picture.width, picture.height)
        mid = resized(picture, max(1, round(picture.width * k)), max(1, round(picture.height * k)))
        over(img, mid, round(x - mid.width / 2), round(y - mid.height / 2))
    else:
        first = "".join(word[0] for word in text.replace("|", " ").split())[:3].upper()
        rows, size = _lines(font, first, r * 0.85, r * 0.6, 1)
        lay(img, mask(written(font, rows, size, x, y), w, h), extra)


def _area(shape: list) -> float:
    """With a sign: holes run the other way round than the letter around them."""
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(shape, [*shape[1:], shape[0]]))


def _stencil(img, font, text, small, colours, picture, _):
    w, h = img.width, img.height
    m = min(w, h) * 0.05
    big, tiny, size = _words(img, font, text, small, _beside(img, picture, (m, m, w - m, h - m)))
    shape = mask([*big, *tiny], w, h)
    if "stencil" not in font.path.stem.lower():  # what is inside of an O would fall out of the plate: it hangs on a bridge above and below
        sizes = [_area(s) for s in big]
        most = max(sizes, key=abs)
        for hole in (s for s, v in zip(big, sizes) if v * most < 0):
            half = max(1, round(size * 0.022))
            middle, high = round((min(p[0] for p in hole) + max(p[0] for p in hole)) / 2), size * 0.3
            for y in range(max(0, round(min(p[1] for p in hole) - high)), min(h, round(max(p[1] for p in hole) + high))):
                if not any(min(p[1] for p in s) <= y <= max(p[1] for p in s) and min(p[0] for p in s) <= middle <= max(p[0] for p in s)
                           for s, v in zip(big, sizes) if v * most > 0):
                    continue
                shape[y * w + max(0, middle - half) : y * w + min(w, middle + half)] = bytes(max(0, min(w, middle + half) - max(0, middle - half)))
    lay(img, shape, colours[1])


# ---- patterns and wear ------------------------------------------------------------------------------------------------------------


def noise(width: int, height: int, cell: int, dice: random.Random) -> list[float]:
    """Soft random hills, 0 to 1, that go on without a seam."""
    nx, ny = max(1, round(width / cell)), max(1, round(height / cell))
    grid = [[dice.random() for _ in range(nx)] for _ in range(ny)]
    ease = [t * t * (3 - 2 * t) for t in (i / 256 for i in range(257))]
    along = []
    for x in range(width):
        p = x * nx / width
        i = int(p)
        along.append((i % nx, (i + 1) % nx, ease[int((p - i) * 256)]))
    out = []
    for y in range(height):
        p = y * ny / height
        j = int(p)
        t = ease[int((p - j) * 256)]
        a, b = grid[j % ny], grid[(j + 1) % ny]
        row = [c + (d - c) * t for c, d in zip(a, b)]
        out += [row[i] + (row[k] - row[i]) * u for i, k, u in along]
    return out


def camo(size: tuple, colours: list, scale: float = 1.0, seed: int = 1, blocks: bool = False) -> Image:
    """Patches in 2 to 6 colours that repeat without a seam."""
    w, h = size
    if not 2 <= len(colours) <= 6:
        raise ForgeError(f"{len(colours)} colours for a camouflage", 'two to six, for example --colours "#4b5320,#2f3a1c,#8a7f5c,#1d1d18"')
    if not (32 <= w <= 2048 and 32 <= h <= 2048):
        raise ForgeError(f"--size {w}x{h}", "32 to 2048 pixels a side")
    dice, rgb = random.Random(seed), [parse_colour(c) for c in colours]
    step = max(4, round(min(w, h) / 64)) if blocks else 1
    gw, gh = w // step, h // step
    cell = max(3, min(gw, gh) * 0.2 * scale)
    index = [0] * (gw * gh)
    for n in range(1, len(rgb)):
        hills = [a * 0.68 + b * 0.24 + c * 0.08 for a, b, c in zip(noise(gw, gh, cell, dice), noise(gw, gh, max(2, cell / 2.3), dice), noise(gw, gh, max(2, cell / 5), dice))]
        line = sorted(hills[:: max(1, len(hills) // 5000)])
        above = line[int(len(line) * (1 - 0.95 / (n + 1)))]  # so that all of them get about the same
        index = [n if v > above else i for v, i in zip(hills, index)]
    img = blank(gw, gh, (0, 0, 0, 255))
    for k in range(3):
        table = [c[k] for c in rgb]
        img.data[k::4] = bytes([table[i] for i in index])
    return resized(img, w, h, sharp=True) if step > 1 else img


def wear(img: Image, strength: float, seed: int = 1, colour: tuple = (66, 52, 40)) -> Image:
    """Dirt in patches, streaks that ran down, scratches, a worn rim. 0.2 is used, 0.5 is old, 0.9 is a wreck."""
    if not 0 < strength <= 1:
        raise ForgeError(f"--wear {strength:g}", "above 0 and up to 1: 0.2 is used, 0.5 is old, 0.9 is a wreck")
    dice, w, h = random.Random(seed), img.width, img.height
    out = Image(w, h, bytearray(img.data))
    alpha = bytes(out.data[3::4])
    side = min(w, h)
    patches = [a * 0.6 + b * 0.4 for a, b in zip(noise(w, h, side * 0.3, dice), noise(w, h, max(3, side * 0.05), dice))]
    streaks = noise(w, 4, max(2, side * 0.012), dice)[:w]
    line = 0.86 - 0.45 * strength
    dirt = bytearray()
    for y in range(h):
        row = patches[y * w : (y + 1) * w]
        rim = max(0.0, 1 - min(y, h - 1 - y) / (side * 0.09)) * 0.25
        down = 0.35 * strength * y / h
        dirt += bytes([min(255, max(0, int(((v + rim - line) * 2.4 + max(0.0, s - 0.72) * down * 6) * 200))) for v, s in zip(row, streaks)])
    lay_inside(out, dirt, colour, min(1.0, 0.45 + strength * 0.5), alpha)
    scratches = []
    for _ in range(round(8 + 70 * strength)):
        x, y, turn, long = dice.uniform(0, w), dice.uniform(0, h), dice.uniform(0, math.pi), side * dice.uniform(0.02, 0.22)
        dx, dy, thick = math.cos(turn) * long, math.sin(turn) * long, dice.uniform(0.3, 1.1) * side / 512
        nx, ny = -math.sin(turn) * thick, math.cos(turn) * thick
        scratches.append([(x, y), (x + dx / 2 + nx, y + dy / 2 + ny), (x + dx, y + dy), (x + dx / 2 - nx, y + dy / 2 - ny)])
    lay_inside(out, mask(scratches, w, h), (205, 200, 190), 0.35 + 0.35 * strength, alpha)
    if strength > 0.45:  # flakes that are gone
        fine = noise(w, h, max(3, side * 0.03), dice)
        gone = bytes([255 if a * 0.55 + b * 0.45 > 1.08 - strength * 0.45 else 0 for a, b in zip(patches, fine)])
        lay_inside(out, gone, tuple(round(c * 0.7) for c in colour), 0.85, alpha)
    return out


def lay_inside(img: Image, m: bytes, colour: tuple, strength: float, alpha: bytes) -> None:
    """Paint without making anything visible that was not."""
    for k in range(3):
        img.data[k::4] = bytes([o + round((colour[k] - o) * a * strength / 255) for o, a in zip(img.data[k::4], m)])
    img.data[3::4] = alpha


def resized(img: Image, width: int, height: int, sharp: bool = False) -> Image:
    """Smaller by averaging, larger by the nearest pixel."""
    if (width, height) == (img.width, img.height):
        return img
    out = blank(width, height)
    if sharp or width >= img.width or height >= img.height:
        columns = [x * img.width // width * 4 for x in range(width)]
        for y in range(height):
            row = img.data[y * img.height // height * img.width * 4 :][: img.width * 4]
            out.data[y * width * 4 : (y + 1) * width * 4] = b"".join(bytes(row[c : c + 4]) for c in columns)
        return out
    spans = [(x * img.width // width, max(x * img.width // width + 1, (x + 1) * img.width // width)) for x in range(width)]
    for y in range(height):
        top, end = y * img.height // height, max(y * img.height // height + 1, (y + 1) * img.height // height)
        step = max(1, (end - top) // 4)
        rows = [img.data[r * img.width * 4 : (r + 1) * img.width * 4] for r in range(top, end, step)]
        for x, (a, b) in enumerate(spans):
            jump = max(1, (b - a) // 4) * 4
            seen = [row[i : i + 4] for row in rows for i in range(a * 4, b * 4, jump)]
            full = sum(p[3] for p in seen)
            at = (y * width + x) * 4
            if full:
                out.data[at : at + 4] = bytes([*(sum(p[k] * p[3] for p in seen) // full for k in range(3)), full // len(seen)])
    return out

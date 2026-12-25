"""A small picture in memory: filled polygons, lines and text, saved as PNG. Enough for a floor plan, without any dependency."""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

from ..util import write_bytes

# The usual 5x7 terminal letters from space to z, five columns each, lowest bit at the top.
_FONT = bytes.fromhex(
    "000000000000005f00000007000700147f147f14242a7f2a12231308646236495522500005030000001c2241000041221c0014083e081408083e080800503000000808080808"
    "006060000020100804023e5149453e00427f400042615149462141454b311814127f1027454545393c4a49493001710905033649494936064949291e00363600000056360000"
    "0814224100141414141400412214080201510906324979413e7e1111117e7f494949363e414141227f4141221c7f494949417f090909013e4149497a7f0808087f00417f4100"
    "2040413f017f081422417f404040407f020c027f7f0408107f3e4141413e7f090909063e4151215e7f09192946464949493101017f01013f4040403f1f2040201f3f4038403f"
    "631408146307087008076151494543007f41410002040810200041417f0004020102044040404040000102040020545454787f484444383844444420384444487f3854545418"
    "087e0901020c5252523e7f0804047800447d40002040443d007f1028440000417f40007c041804787c0804047838444444387c14141408081414187c7c080404084854545420"
    "043f4440203c4040207c1c2040201c3c4030403c44281028440c5050503c4464544c44")


class Canvas:
    def __init__(self, width: int, height: int, colour=(255, 255, 255)):
        self.width, self.height = width, height
        self.pixels = bytearray(bytes(colour) * (width * height))

    def _span(self, y: int, x0: int, x1: int, colour):
        x0, x1 = max(x0, 0), min(x1, self.width)
        if 0 <= y < self.height and x1 > x0:
            i = (y * self.width + x0) * 3
            self.pixels[i:i + (x1 - x0) * 3] = bytes(colour) * (x1 - x0)

    def polygon(self, points, colour):
        """Filled, even-odd."""
        if len(points) < 3:
            return
        ring = list(zip(points, [*points[1:], points[0]]))
        for y in range(max(0, int(min(p[1] for p in points))), min(self.height, int(max(p[1] for p in points)) + 1)):
            yc = y + 0.5
            hits = sorted(a[0] + (b[0] - a[0]) * (yc - a[1]) / (b[1] - a[1]) for a, b in ring if (a[1] <= yc) != (b[1] <= yc))
            for x0, x1 in zip(hits[::2], hits[1::2]):
                self._span(y, round(x0), round(x1), colour)

    def line(self, a, b, colour, width: float = 1.0):
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = max((dx * dx + dy * dy) ** 0.5, 1e-6)
        if width <= 1.5:
            steps = int(max(abs(dx), abs(dy))) + 1
            for i in range(steps + 1):
                x, y = int(a[0] + dx * i / steps), int(a[1] + dy * i / steps)
                self._span(y, x, x + 1, colour)
            return
        ox, oy, ex, ey = -dy / n * width / 2, dx / n * width / 2, dx / n * width / 2, dy / n * width / 2
        self.polygon([(a[0] - ex + ox, a[1] - ey + oy), (b[0] + ex + ox, b[1] + ey + oy), (b[0] + ex - ox, b[1] + ey - oy),
                      (a[0] - ex - ox, a[1] - ey - oy)], colour)

    def outline(self, points, colour, width: float = 1.0):
        for a, b in zip(points, [*points[1:], points[0]]):
            self.line(a, b, colour, width)

    def text(self, x: float, y: float, text: str, colour=(20, 20, 20), size: int = 2, centred: bool = False, paper=None) -> int:
        """Draw text with its top left (or middle) at x, y. Returns its width."""
        wide = len(text) * 6 * size
        if centred:
            x, y = x - wide / 2, y - 3.5 * size
        x, y = int(x), int(y)
        if paper:
            for row in range(-size, 8 * size):
                self._span(y + row, x - size, x + wide, paper)
        for i, c in enumerate(text):
            k = (ord(c) - 32) * 5
            for col, bits in enumerate(_FONT[k:k + 5] if 0 <= k < len(_FONT) else b"\x7f\x41\x41\x41\x7f"):
                for row in range(7):
                    if bits >> row & 1:
                        for s in range(size):
                            self._span(y + row * size + s, x + (i * 6 + col) * size, x + (i * 6 + col + 1) * size, colour)
        return wide

    def save(self, path) -> str:
        stride = self.width * 3
        raw = b"".join(b"\0" + self.pixels[y * stride:(y + 1) * stride] for y in range(self.height))

        def chunk(tag, body):
            return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
        write_bytes(Path(path), b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0,
                                                                                  0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))
        return str(Path(path).resolve())

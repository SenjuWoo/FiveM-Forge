"""Any picture in, the DDS the game wants out.

    plan(path)            -> Plan(format, size, mips, why)      looks at the pixels, not only at the name
    encode(path, folder)  -> (dds file, plan)

Formats: BC1 opaque, BC3 with transparency, BC5 for normal maps, uncompressed for script_rt_* render targets, BC7 on request.
Sides become powers of two, never larger than the picture by more than an eighth, and mips stop where the short side is 4 pixels.
"""

from __future__ import annotations

import re
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import rage
from ..clothing import images as pixels
from ..util import ForgeError

EXTENSIONS = {".png", ".dds", ".tga", ".jpg", ".jpeg", ".bmp", ".psd"}
NORMAL = ("_n", "_nrm", "_nm", "_norm", "_normal", "_bump", "_ddn")
SHINE = re.compile(r"(?:^|_)spec(?:ular)?(?:_|\d|$)")  # its alpha is a number of its own (the grain on a ped), not transparency
BYTES = {"BC1": 0.5, "BC4": 0.5, "BC3": 1, "BC5": 1, "BC7": 1, "RGBA": 4}


@dataclass
class Plan:
    name: str
    format: str
    width: int
    height: int
    mips: int
    was: tuple  # size of the picture
    why: str

    @property
    def bytes(self) -> int:
        return round(sum(max(1, self.width >> i) * max(1, self.height >> i) for i in range(self.mips)) * BYTES[self.format])

    def row(self) -> str:
        shrunk = f" (from {self.was[0]}x{self.was[1]})" if (self.width, self.height) != self.was else ""
        mips = f"{self.mips} mip{'s' if self.mips != 1 else ''}"
        return f"{self.name} {self.width}x{self.height}{shrunk} {self.format} {mips} {round(self.bytes / 1024)} KiB: {self.why}"


def side(n: int, most: int) -> int:
    """The power of two for a side: the next larger one only when it is within an eighth."""
    p = 4
    while p * 2 <= n:
        p *= 2
    if p != n and n * 8 >= p * 2 * 7:
        p *= 2
    return min(p, most)


def fit(w: int, h: int, most: int) -> tuple[int, int]:
    """Both sides as powers of two, halved together until the longer one fits, so the picture keeps its shape."""
    a, b = side(w, 1 << 14), side(h, 1 << 14)
    while max(a, b) > max(most, 4):
        a, b = max(4, a // 2), max(4, b // 2)
    return a, b


def load(path: Path) -> pixels.Image:
    if path.suffix.lower() not in EXTENSIONS:
        raise ForgeError(f"{path.name} is not a picture the forge reads", f"use {', '.join(sorted(EXTENSIONS))}")
    if not path.is_file():
        raise ForgeError(f"no picture {path}", "check the path")
    if path.suffix.lower() == ".psd":
        try:
            return read_psd(path)
        except struct.error:
            raise ForgeError(f"{path.name} ends too early", "save it again, or export a PNG") from None
    img = pixels.load(path)
    if path.suffix.lower() == ".dds" and _two_channels(path):
        depth = [[round(255 * (max(0.0, 1 - (r / 127.5 - 1) ** 2 - (g / 127.5 - 1) ** 2) ** 0.5 + 1) / 2) for g in range(256)] for r in range(256)]
        img.data[2::4] = bytes(depth[r][g] for r, g in zip(img.channel(0), img.channel(1)))
    return img


def _two_channels(path: Path) -> bool:
    """BC5 holds red and green only. The third part of a normal follows from them, and a paint program wants to see it."""
    with open(path, "rb") as f:
        d = f.read(132)
    return d[84:88] in (b"ATI2", b"BC5U") or d[84:88] == b"DX10" and struct.unpack("<I", d[128:132])[0] in (82, 83, 84)


def is_normal_map(img: pixels.Image) -> bool:
    """Tangent space normals: blue high almost everywhere, red and green around the middle, and vectors of length one."""
    step = max(1, len(img.data) // 4 // 4096)
    d = img.data
    good = seen = 0
    r_sum = g_sum = 0
    for i in range(0, len(d) - 3, step * 4):
        x, y, z = d[i] / 127.5 - 1, d[i + 1] / 127.5 - 1, d[i + 2] / 127.5 - 1
        good += z > 0.3 and 0.8 < x * x + y * y + z * z < 1.25
        r_sum, g_sum, seen = r_sum + x, g_sum + y, seen + 1
    return seen > 0 and good > seen * 0.9 and abs(r_sum / seen) < 0.2 and abs(g_sum / seen) < 0.2


def plan(path, img: pixels.Image, name: str = "", fmt: str = "auto", most: int = 2048, mips: bool | None = None) -> Plan:
    name = (name or Path(path).stem).lower()
    w, h = fit(img.width, img.height, most)
    if fmt != "auto":
        fmt = fmt.upper()
        if fmt not in BYTES:
            raise ForgeError(f"no texture format {fmt!r}", f"choose from auto, {', '.join(BYTES)}")
        why = "as asked"
    elif name.startswith("script_rt"):
        fmt, why = "RGBA", "a render target must stay uncompressed"
    elif is_normal_map(img):
        fmt, why = "BC5", "a normal map, green pointing down (--opengl when it points up)"
    elif img.opaque:
        fmt, why = "BC1", "no transparency"
    else:
        fmt, why = "BC3", "has transparency"
    if name.startswith("script_rt"):
        if fmt != "RGBA":
            raise ForgeError(
                f"{name} is a render target: the client refuses it when it is compressed", "leave the format to the forge or pass --format RGBA"
            )
        mips = bool(mips)
    if name.endswith(NORMAL) and fmt == "BC1" and why != "as asked":
        why += "; named like a normal map, but its pixels are not one"
    return Plan(name, fmt, w, h, 1 if mips is False else rage.mip_count(w, h), (img.width, img.height), why)


def encode(path, folder, name: str = "", fmt: str = "auto", most: int = 2048, mips: bool | None = None, opengl: bool = False) -> tuple[Path, Plan]:
    """opengl: the picture is a normal map with green up, turn it down."""
    path = Path(path)
    img = load(path)
    p = plan(path, img, name, fmt, most, mips)
    if opengl:
        img.turn_green()
        p.why = p.why.partition(",")[0] + ", green turned down"
    if any(c in p.name for c in ' <>:"/\\|?*') or not p.name.isascii():
        raise ForgeError(f"{p.name!r} cannot be a texture name", "use letters, digits and underscores; --name sets another one")
    with tempfile.TemporaryDirectory(prefix="forge-psd-") as td:
        source = img.save(Path(td) / "flat.png") if opengl or path.suffix.lower() == ".psd" else path
        size = (p.width, p.height) if (p.width, p.height) != p.was else None
        return rage.dds(source, folder, fmt=p.format, size=size, name=p.name, mips=p.mips > 1,
                        dither=not p.name.lower().endswith(NORMAL), data=bool(SHINE.search(p.name.lower()))), p


# ---- Photoshop ---------------------------------------------------------------------------------------------------------


def read_psd(path: Path) -> pixels.Image:
    """The flattened picture every .psd carries when it was saved with maximum compatibility (the default)."""
    d = path.read_bytes()
    if len(d) < 26 or d[:4] != b"8BPS" or d[4:6] != b"\0\1":
        raise ForgeError(f"{path.name} is not a .psd file" + (" but a large document (.psb)" if d[4:6] == b"\0\2" else ""), "save it as PNG")
    channels, h, w, depth, mode = struct.unpack(">HIIHH", d[12:26])
    if depth != 8 or mode not in (1, 3) or not w or not h or w * h > 1 << 28:
        raise ForgeError(
            f"{path.name} is {depth} bit, colour mode {mode}: only 8 bit RGB and greyscale are read",
            "convert it in the paint program, or save it as PNG",
        )
    at = 26
    layers = 0
    for part in range(3):  # colour table, image resources, layers
        size = struct.unpack(">I", d[at : at + 4])[0]
        if part == 2 and size >= 6:
            layers = struct.unpack(">h", d[at + 8 : at + 10])[0]
        at += 4 + size
    packed = struct.unpack(">H", d[at : at + 2])[0]
    at += 2
    colours = 3 if mode == 3 else 1
    clear = channels > colours and layers < 0  # a negative count says that the next channel is the transparency
    use = colours + clear
    planes = []
    if packed == 0:
        planes = [d[at + i * w * h : at + (i + 1) * w * h] for i in range(use)]
    elif packed == 1:
        sizes = struct.unpack(f">{h * channels}H", d[at : at + 2 * h * channels])
        at += 2 * h * channels
        for c in range(use):
            rows = []
            for n in sizes[c * h : (c + 1) * h]:
                rows.append(_unpack_bits(d[at : at + n], w))
                at += n
            planes.append(b"".join(rows))
    else:
        raise ForgeError(f"{path.name} stores its picture with an unusual compression", "save it as PNG")
    if len(planes) != use or any(len(p) != w * h for p in planes):
        raise ForgeError(f"{path.name} holds no complete flattened picture", "save it with maximum compatibility, or export a PNG")
    rgb = planes[:3] if colours == 3 else planes[:1] * 3
    data = bytearray(w * h * 4)
    alpha = planes[colours] if clear else b"\xff" * (w * h)
    for i in range(3):
        data[i::4] = rgb[i] if not clear else _off_white(rgb[i], alpha)
    data[3::4] = alpha
    return pixels.Image(w, h, data)


def _off_white(colour: bytes, alpha: bytes) -> bytes:
    """Photoshop blends the flattened picture with white: take that out again, or soft edges get a bright rim."""
    if min(alpha) == 255:
        return colour
    return bytes(c if a == 255 or a == 0 else max(0, min(255, (c * 255 - 255 * (255 - a)) // a)) for c, a in zip(colour, alpha))


def _unpack_bits(row: bytes, width: int) -> bytes:
    out, i = bytearray(), 0
    while i < len(row) and len(out) < width:
        n = row[i]
        if n < 128:
            out += row[i + 1 : i + 2 + n]
            i += n + 2
        else:
            if n > 128:
                out += row[i + 1 : i + 2] * (257 - n)
            i += 2 if n > 128 else 1
    return bytes(out[:width])

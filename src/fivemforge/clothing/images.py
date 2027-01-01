"""Pixels without a picture library: texconv reads and scales every format, zlib writes PNG, colour work is table lookups.

img = load("shirt.png")            # Image: width, height, RGBA bytes; also .ytd (its first texture), .dds, .tga, .jpg
img = tint(img, (20, 20, 24))      # recolour: keeps folds and shading
img.paste(tile, x, y)
img.save("out.png")
ytd(source, out, name)             # encode with mips and pack into a texture dictionary
"""

from __future__ import annotations

import operator
import struct
import tempfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .. import rage
from ..util import ForgeError, run_proc, tail, which, write_bytes
from . import rsc
from .names import IMAGES

USAGE = {"diffuse": "DIFFUSE", "normal": "NORMAL", "specular": "SPECULAR"}


@dataclass
class Image:
    width: int
    height: int
    data: bytearray  # RGBA, top row first

    def channel(self, i: int) -> bytes:
        return bytes(self.data[i::4])

    @property
    def opaque(self) -> bool:
        return min(self.channel(3)) == 255

    def turn_green(self) -> None:
        """A normal map with green up (OpenGL, the way of model files) becomes one with green down (DirectX, the way of the game), or back."""
        self.data[1::4] = self.channel(1).translate(bytes(range(255, -1, -1)))

    def save(self, path) -> Path:
        row, raw = self.width * 4, bytearray()
        for y in range(self.height):
            raw += b"\0" + self.data[y * row : (y + 1) * row]

        def chunk(kind: bytes, body: bytes) -> bytes:
            return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

        write_bytes(
            Path(path),
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", self.width, self.height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""),
        )
        return Path(path)

    def paste(self, img: Image, x: int, y: int) -> None:
        """Replace a rectangle, transparency included."""
        for row in range(img.height):
            i = ((y + row) * self.width + x) * 4
            self.data[i : i + img.width * 4] = img.data[row * img.width * 4 : (row + 1) * img.width * 4]

    def blend(self, x: int, y: int, colour: tuple, alpha: float) -> None:
        """Paint one pixel; alpha 0 to 1. What was transparent becomes visible as far as it is painted."""
        i = (y * self.width + x) * 4
        d = self.data
        for k in range(3):
            d[i + k] = round(d[i + k] + (colour[k] - d[i + k]) * alpha)
        d[i + 3] = max(d[i + 3], round(255 * alpha))


def blank(width: int, height: int, colour: tuple = (0, 0, 0, 0)) -> Image:
    return Image(width, height, bytearray(bytes(colour) * (width * height)))


def _texconv(*args) -> None:
    exe = which("texconv")
    if not exe:
        raise ForgeError("the texture tool is missing", "fivemforge setup texconv", next="fivemforge setup texconv")
    r = run_proc([exe, "-nologo", "-y", "--ignore-srgb", *args], timeout=300)
    if r["code"] != 0:
        raise ForgeError(
            f"{Path(str(args[-1])).name} cannot be read as an image: {' '.join(tail(r['stdout'] + r['stderr'], 2))}", "use png, tga, jpg, bmp or dds"
        )


def load(path, size: tuple[int, int] | None = None) -> Image:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no image {path}", "check the path")
    if path.suffix.lower() not in IMAGES | {".ytd"}:
        raise ForgeError(f"{path.name} is not an image", f"use {', '.join(sorted(IMAGES))} or a .ytd")
    with tempfile.TemporaryDirectory(prefix="forge-img-") as td:
        src, out = Path(td) / f"in{path.suffix.lower()}", Path(td) / "out"
        out.mkdir()
        if path.suffix.lower() == ".ytd":
            src = unpack(path, Path(td) / "ytd")[0]
        else:
            src.write_bytes(path.read_bytes())
        _texconv(*(["-w", size[0], "-h", size[1]] if size else []), "-f", "R8G8B8A8_UNORM", "-m", 1, "-dx9", "-o", out, src)
        d = next(out.glob("*.dds")).read_bytes()
    height, width = struct.unpack("<II", d[12:20])
    pixels = bytearray(d[128 : 128 + width * height * 4])
    if len(pixels) != width * height * 4:
        raise ForgeError(f"{path.name} did not decode", "open and save the image again as PNG")
    return Image(width, height, pixels)


def unpack(ytd_file, folder: Path) -> list[Path]:
    """The textures of a .ytd as .dds files, in the order of the dictionary."""
    names = [t.name for t in rsc.textures(ytd_file)]
    if not names:
        raise ForgeError(f"{Path(ytd_file).name} holds no texture", "export it again")
    folder = Path(folder)
    rage.to_xml(ytd_file, folder / (Path(ytd_file).name + ".xml"), tex=folder)
    found = {f.stem.lower(): f for f in folder.rglob("*.dds")}
    return [found[n.lower()] for n in names if n.lower() in found]


# ---- colour -----------------------------------------------------------------------------------------------------------


def parse_colour(text: str) -> tuple[int, int, int]:
    named = {
        "black": "1c1c20",
        "white": "f2f2f0",
        "red": "a81e22",
        "blue": "20408c",
        "navy": "1b2440",
        "green": "2c5a34",
        "olive": "55592f",
        "yellow": "e0b321",
        "orange": "d8641e",
        "purple": "5b2e84",
        "pink": "e27fa5",
        "brown": "5a3a26",
        "tan": "b8946a",
        "beige": "cfc0a4",
        "grey": "7c7c80",
        "gray": "7c7c80",
    }
    t = named.get(text.strip().lower(), text.strip().lstrip("#"))
    if len(t) == 3:
        t = "".join(c * 2 for c in t)
    try:
        r, g, b = bytes.fromhex(t)
    except ValueError:
        raise ForgeError(f"{text!r} is not a colour", f"use #rrggbb or one of {', '.join(sorted(set(named) - {'gray'}))}") from None
    return r, g, b


def _clamp(values) -> bytes:
    return bytes(max(0, min(255, round(v))) for v in values)


def luminance(img: Image) -> bytes:
    parts = [img.channel(i).translate(_clamp(v * f for v in range(256))) for i, f in enumerate((0.299, 0.587, 0.114))]
    return bytes(map(min, map(sum, zip(*parts)), b"\xff" * (img.width * img.height)))


def mean(channel: bytes, alpha: bytes) -> float:
    """Average over the visible pixels."""
    used = [v for v, a in zip(channel, alpha) if a > 127] or channel
    return sum(used) / len(used)


def tint(img: Image, colour: tuple, mask: Image | None = None) -> Image:
    """The garment in another colour: its average becomes `colour`, folds and prints keep their contrast. White in `mask` is recoloured."""
    light, alpha = luminance(img), img.channel(3)
    middle = max(8.0, mean(light, alpha))
    # contrast fades towards white and black so that a dark base can become white and a white base black
    target = 0.299 * colour[0] + 0.587 * colour[1] + 0.114 * colour[2]
    out = Image(img.width, img.height, bytearray(img.data))
    where = _mask(mask, img) if mask else None
    for i in range(3):

        def curve(v: int, c: int = colour[i]) -> float:
            shade = v / middle
            if shade <= 1 or target >= middle:
                return c * shade if shade <= 1 else c + (255 - c) * (1 - 1 / shade) * 0.6
            return c + (v - middle) * 0.45

        new = light.translate(_clamp(curve(v) for v in range(256)))
        out.data[i::4] = _mix(img.channel(i), new, where) if where else new
    return out


def _mask(mask: Image, img: Image) -> bytes:
    if (mask.width, mask.height) != (img.width, img.height):
        raise ForgeError(
            f"the mask is {mask.width}x{mask.height}, the texture {img.width}x{img.height}", "make the mask the same size as the texture"
        )
    return bytes(map(min, luminance(mask), mask.channel(3)))


def _mix(old: bytes, new: bytes, where: bytes) -> bytes:
    return bytes((o * (255 - m) + n * m + 127) // 255 for o, n, m in zip(old, new, where))


def gloss(rough: Image) -> Image:
    """A specular map from a roughness map: red says how strong the shine is, green how sharp; blue and alpha stay 0 (no grain).
    Laid through what the game's own maps have: cloth 22/30, skin and leather about 110 to 160/45, metal and lacquer 226/200."""
    out, value = blank(rough.width, rough.height), rough.channel(1)
    out.data[0::4] = value.translate(_clamp((255 - v) * 1.1 for v in range(256)))
    out.data[1::4] = value.translate(_clamp(28 + 330 * (1 - v / 255) ** 3 for v in range(256)))
    return out


def shine(picture, folder: Path) -> Path:
    """A specular map somebody gives. In a grey picture blue and alpha say nothing about a grain, so it gets none."""
    img = load(picture)
    if img.channel(0) == img.channel(1) == img.channel(2):
        img.data[2::4] = img.data[3::4] = bytes(img.width * img.height)
    return img.save(folder / "shine.png")


def is_hair_mask(img: Image) -> bool:
    """Hair is coloured by the game: green is the place on the ramp of the hair colour, red the share of the highlight colour, blue is empty."""
    return mean(img.channel(2), img.channel(3)) < 8


def hair_mask(img: Image) -> Image:
    """A picture of hair in any colour as such a mask, spread like the game's own hair: green 10 to 150, red only on the brightest strands."""
    light, alpha = luminance(img), img.channel(3)
    seen = sorted(v for v, a in zip(light, alpha) if a > 127) or [0, 255]
    low, high = seen[len(seen) // 20], seen[len(seen) * 19 // 20]
    span = max(24, high - low)
    out = blank(img.width, img.height)
    out.data[1::4] = light.translate(_clamp(10 + (v - low) / span * 140 for v in range(256)))
    out.data[0::4] = light.translate(_clamp(((v - low) / span - 0.6) * 280 for v in range(256)))
    out.data[3::4] = alpha
    return out


def difference(a: Image, b: Image) -> int:
    """How many pixels differ visibly."""
    return sum(1 for d in map(max, *(map(abs, map(operator.sub, a.channel(i), b.channel(i))) for i in range(4))) if d > 8)


# ---- texture dictionaries ---------------------------------------------------------------------------------------------------


def texture_xml(name: str, dds: Path, usage: str = "diffuse") -> str:
    """One <Item> of a texture dictionary."""
    width, height, mips = rage.dds_size(dds)
    return (
        f'<Item><Name>{name}</Name><Unk32 value="128" /><Usage>{USAGE[usage]}</Usage><UsageFlags>UNK24</UsageFlags><ExtraFlags value="0" />'
        f'<Width value="{width}" />'
        f'<Height value="{height}" /><MipLevels value="{mips}" /><Format>{dds_format(dds)}</Format><FileName>{dds.name}</FileName></Item>'
    )


def dds_format(dds: Path) -> str:
    d = Path(dds).read_bytes()[:148]
    code = d[84:88]
    if code == b"DX10":
        return {71: "D3DFMT_DXT1", 77: "D3DFMT_DXT5", 80: "D3DFMT_ATI1", 83: "D3DFMT_ATI2", 98: "D3DFMT_BC7", 87: "D3DFMT_A8R8G8B8"}.get(
            struct.unpack("<I", d[128:132])[0], ""
        )
    return {
        b"DXT1": "D3DFMT_DXT1",
        b"DXT5": "D3DFMT_DXT5",
        b"ATI1": "D3DFMT_ATI1",
        b"BC4U": "D3DFMT_ATI1",
        b"ATI2": "D3DFMT_ATI2",
        b"BC5U": "D3DFMT_ATI2",
        b"\0\0\0\0": "D3DFMT_A8R8G8B8",
    }.get(code, "")


def encode(source, folder: Path, name: str, fmt: str = "auto", max_size: int = 2048, data: bool = False) -> Path:
    """An image as .dds: power of two, mips down to a short side of 4; `auto` = BC1 without transparency, BC3 with it, like the game's own clothing."""
    source = Path(source)
    with tempfile.TemporaryDirectory(prefix="forge-enc-") as td:
        size = None
        img = None
        if source.suffix.lower() == ".ytd" or fmt == "auto" or source.suffix.lower() != ".dds":
            img = load(source)
            side = [_power(v, max_size) for v in (img.width, img.height)]
            size = (side[0], side[1]) if side != [img.width, img.height] else None
        if fmt == "auto":
            fmt = "BC1" if img.opaque else "BC3"
        if source.suffix.lower() == ".ytd":
            source = img.save(Path(td) / "image.png")
        return rage.dds(source, folder, fmt=fmt, size=size, name=name, dither=True, data=data)


def _power(v: int, most: int) -> int:
    p = 4
    while p * 1.5 <= v:  # nearest power of two: 700 -> 512, 800 -> 1024
        p *= 2
    return min(p, most)


def ytd(source, out: Path, name: str, fmt: str = "auto") -> None:
    ytds([(source, out, name, fmt)])


def ytds(jobs: list, max_size: int = 2048) -> None:
    """[(image, .ytd, texture name, format)] -> texture dictionaries with one texture each, as clothing and tattoos need them."""
    with tempfile.TemporaryDirectory(prefix="forge-ytd-") as td:

        def one(job) -> list:
            i, (source, out, name, fmt) = job
            out, home = Path(out), Path(td) / str(i)
            dds = encode(source, home / out.stem, name, fmt, max_size)
            xml = home / f"{out.name}.xml"
            xml.write_text(
                f'<?xml version="1.0" encoding="UTF-8"?>\n<TextureDictionary>{texture_xml(name, dds)}</TextureDictionary>\n', encoding="utf-8"
            )
            out.parent.mkdir(parents=True, exist_ok=True)
            return ["to-bin", xml, out]  # finds the .dds in the folder named like the asset

        with ThreadPoolExecutor(4) as pool:
            todo = list(pool.map(one, enumerate(jobs)))
        for (_, out, *_), got in zip(jobs, rage.batch(todo)):
            if got.get("ok") is False or got.get("not_imported"):
                raise ForgeError(
                    f"{Path(out).name}: {got.get('error') or got['not_imported'][:3]}", "check the image; if it opens elsewhere, report this"
                )

"""The built-in material palette: tileable colour, normal and specular textures computed here, so an interior needs no asset files.

    m = surface("brick #a5553f", "my_bar")          # palette name, optional colour; or a dict with the user's own images
    m.shader, m.size, m.collision                   # shader with its texture names, metres one tile covers, surface sound
    encode([m, ...], folder)                        # the DDS files, from a cache after the first time

Normal maps are written the way the game reads them: green points down the image (DirectX style). Images in the other style,
which is what most downloads and every glTF file use, are flipped on the way in.
"""
from __future__ import annotations

import hashlib
import math
import random
import re
import shutil
import struct
import zlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .. import rage
from ..util import ForgeError, home, run_proc, which, write_bytes
from .bounds import material_id
from .drawable import SHADERS, Shader, Texture

SIZE = 512
VERSION = 4  # raise it when a generator changes, or the cache keeps the old picture


# ---- pictures as flat lists of floats, row by row ---------------------------------------------------------------------

def noise(cols: int, rows: int, seed: int) -> list[float]:
    """Smooth tileable noise from 0 to 1 with cols x rows cells."""
    rng = random.Random(seed)
    grid = [[rng.random() for _ in range(cols)] for _ in range(rows)]

    def axis(n):
        out = []
        for i in range(SIZE):
            f = i * n / SIZE
            c = int(f)
            t = f - c
            out.append((c % n, (c + 1) % n, t * t * (3 - 2 * t)))
        return out
    xs, out = axis(cols), []
    for a, b, t in axis(rows):
        row = [p + (q - p) * t for p, q in zip(grid[a], grid[b])]
        out += [row[i] + (row[j] - row[i]) * s for i, j, s in xs]
    return out


def layers(*parts, seed: int = 1) -> list[float]:
    """Weighted sum of noises, (weight, cols, rows) each, scaled to 0..1."""
    total = sum(p[0] for p in parts)
    planes = [(w / total, noise(c, r, seed * 31 + i)) for i, (w, c, r) in enumerate(parts)]
    return [sum(v) for v in zip(*([w * x for x in n] for w, n in planes))]


def grid(cols: float, rows: float, gap: float, shift: float = 0.0, seed: int = 1):
    """(inside 0..1 with soft edges, random value per cell) of a brick or tile pattern; gap in parts of the picture."""
    rng = random.Random(seed)
    tone: dict = {}
    inside, cell = [], []
    for y in range(SIZE):
        v = (y + 0.5) / SIZE * rows
        r = int(v)
        dy = min(v - r, r + 1 - v) / rows
        for x in range(SIZE):
            u = (x + 0.5) / SIZE * cols + (r * shift) % 1.0
            c = int(u)
            d = min(min(u - c, c + 1 - u) / cols, dy) - gap / 2
            inside.append(0.0 if d <= 0 else min(1.0, d * SIZE / 3))
            key = (c % max(1, round(cols)), r)
            if key not in tone:
                tone[key] = rng.random()
            cell.append(tone[key])
    return inside, cell


def png(path: Path, planes, width: int = SIZE, height: int = SIZE) -> Path:
    """Write 8-bit channels (lists of 0..1) as a PNG."""
    channels = [bytes(max(0, min(255, int(v * 255 + 0.5))) for v in p) for p in planes]
    pixels = bytearray(len(channels) * width * height)
    for i, c in enumerate(channels):
        pixels[i::len(channels)] = c
    stride = len(channels) * width
    raw = b"".join(b"\0" + pixels[y * stride:(y + 1) * stride] for y in range(height))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    kind = {1: 0, 3: 2, 4: 6}[len(channels)]
    write_bytes(path, b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, kind, 0, 0,
                                                                        0)) + chunk(b"IDAT", zlib.compress(raw, 6))
                + chunk(b"IEND", b""))
    return path


def normals(height: list[float], depth: float, metres: float):
    """Normal map planes of a height picture: `depth` is its full height in metres, `metres` the width it covers."""
    k = depth / (2 * metres / SIZE)
    n, s = len(height), SIZE
    r, g, b = [], [], []
    for y in range(s):
        row = height[y * s:(y + 1) * s]
        up, down = height[((y - 1) % s) * s:][:s], height[((y + 1) * s) % n:][:s]
        for left, right, a, c in zip(row[-1:] + row[:-1], row[1:] + row[:1], up, down):
            dx, dy = (left - right) * k, (a - c) * k  # y runs down, so this is the slope toward green down
            inv = 0.5 / math.sqrt(dx * dx + dy * dy + 1)
            r.append(dx * inv + 0.5)
            g.append(dy * inv + 0.5)
            b.append(inv + 0.5)
    return r, g, b


# ---- the materials ------------------------------------------------------------------------------------------------------
# Every painter returns (brightness 0..1, amount of the second colour 0..1, height 0..1, gloss 0..1).

def _flat(v: float) -> list[float]:
    return [v] * (SIZE * SIZE)


def _plaster():
    fine = layers((3, 90, 90), (2, 170, 170), (1, 28, 28), seed=3)
    broad = layers((2, 3, 3), (1, 7, 7), seed=4)
    return [0.93 + 0.04 * b + 0.03 * f for b, f in zip(broad, fine)], _flat(0), fine, [0.10 + 0.05 * f for f in fine]


def _concrete():
    broad = layers((4, 3, 3), (3, 6, 6), (2, 14, 14), seed=5)
    fine = layers((2, 60, 60), (3, 150, 150), seed=6)
    pore = [1.0 if p > 0.90 else 0.0 for p in noise(130, 130, 77)]
    return ([0.72 + 0.26 * b + 0.06 * f - 0.10 * p for b, f, p in zip(broad, fine, pore)], _flat(0),
            [0.7 * f + 0.3 * b - 0.5 * p for b, f, p in zip(broad, fine, pore)], [0.10 + 0.16 * b for b in broad])


def _brick():
    inside, tone = grid(4, 12, 0.0105, 0.5, seed=7)
    rough = layers((2, 40, 40), (3, 120, 120), seed=8)
    return ([(0.66 + 0.30 * t + 0.10 * r) if i > 0.5 else 0.88 + 0.12 * r for i, t, r in zip(inside, tone, rough)], [1 - i for i in inside],
            [0.75 * i + 0.25 * r for i, r in zip(inside, rough)], [0.06 + 0.08 * i for i in inside])


def _tiles(n: int, gap: float, seed: int):
    def paint():
        inside, tone = grid(n, n, gap, seed=seed)
        broad = layers((2, 5, 5), (1, 17, 17), seed=seed + 1)
        return ([0.90 + 0.06 * t + 0.04 * b if i > 0.5 else 0.8 for i, t, b in zip(inside, tone, broad)], [1 - i for i in inside],
                inside, [0.75 * i + 0.05 for i in inside])
    return paint


def _checker():
    inside, _ = grid(4, 4, 0.003, seed=11)
    broad = layers((2, 5, 5), (1, 19, 19), seed=12)
    half = SIZE // 4
    second = [float((x // half + y // half) % 2) for y in range(SIZE) for x in range(SIZE)]
    return [(0.90 + 0.10 * b) * (0.6 + 0.4 * i) for b, i in zip(broad, inside)], second, inside, [0.7 * i for i in inside]


def _planks():
    inside, tone = grid(1, 8, 0.0025, 0.37, seed=13)
    grain = layers((3, 4, 90), (3, 9, 170), (2, 2, 34), seed=14)
    return ([(0.62 + 0.24 * t + 0.24 * g) * (0.45 + 0.55 * i) for t, g, i in zip(tone, grain, inside)], _flat(0),
            [0.8 * i + 0.2 * g for i, g in zip(inside, grain)], [0.34 * i + 0.10 * g for i, g in zip(inside, grain)])


def _wood():
    grain = layers((3, 3, 60), (3, 5, 130), (2, 9, 220), seed=16)
    broad = layers((3, 2, 9), (2, 3, 21), seed=15)
    return [0.66 + 0.22 * g + 0.16 * b for g, b in zip(grain, broad)], _flat(0), grain, [0.24 + 0.10 * g for g in grain]


def _carpet():
    tuft = layers((2, 200, 200), (1, 256, 256), seed=17)
    broad = layers((2, 5, 5), (1, 13, 13), seed=18)
    return [0.55 + 0.38 * t + 0.10 * b for t, b in zip(tuft, broad)], _flat(0), tuft, _flat(0.02)


def _ceiling():
    inside, _ = grid(2, 2, 0.02, seed=19)
    speck = noise(200, 200, 20)
    broad = noise(6, 6, 21)
    return ([0.92 + 0.05 * b - (0.22 if s > 0.80 else 0) if i > 0.5 else 0.97 for i, s, b in zip(inside, speck, broad)], _flat(0),
            [(1 - i) + (0 if s > 0.80 else 0.35) * i for i, s in zip(inside, speck)], [0.05 + 0.15 * (1 - i) for i in inside])


def _metal():
    brush = layers((2, 3, 200), (1, 9, 256), seed=22)
    broad = layers((1, 4, 4), seed=23)
    return [0.80 + 0.12 * b + 0.08 * c for b, c in zip(brush, broad)], _flat(0), brush, [0.62 + 0.2 * b for b in brush]


def _sheet():
    wave = [0.5 + 0.5 * math.cos(2 * math.pi * 10 * x / SIZE) for x in range(SIZE)] * SIZE
    broad = layers((3, 4, 4), (1, 30, 30), seed=24)
    return [0.72 + 0.10 * w + 0.18 * b for w, b in zip(wave, broad)], _flat(0), wave, [0.25 + 0.25 * b for b in broad]


def _marble():
    warp = layers((4, 2, 3), (3, 5, 4), (2, 11, 9), (1, 23, 23), seed=25)
    side = layers((3, 5, 3), (2, 12, 9), (1, 31, 31), seed=26)
    fade, broad = noise(5, 5, 27), layers((2, 3, 3), (1, 9, 9), seed=28)
    vein = [max(0.0, 1 - abs(w - 0.5) * 16) ** 2 * f + 0.45 * max(0.0, 1 - abs(s - 0.52) * 24) * (1 - f) + 0.16 * b
            for w, s, f, b in zip(warp, side, fade, broad)]
    return [0.96 + 0.04 * b for b in broad], [min(1.0, v) for v in vein], _flat(0.5), [0.8 - 0.2 * v for v in vein]


def _asphalt():
    chips = layers((3, 128, 128), (2, 220, 220), seed=27)
    broad = layers((2, 4, 4), (1, 9, 9), seed=28)
    return [0.55 + 0.35 * c + 0.12 * b for c, b in zip(chips, broad)], _flat(0), chips, _flat(0.08)


def _paint():
    fine = layers((1, 20, 60), (1, 90, 90), seed=29)
    return [0.96 + 0.04 * f for f in fine], _flat(0), fine, [0.22 + 0.05 * f for f in fine]


def _leather():
    cells = [1 - abs(2 * v - 1) for v in layers((3, 34, 34), (2, 61, 61), seed=31)]
    broad = layers((2, 4, 4), (1, 11, 11), seed=32)
    return ([0.74 + 0.16 * b + 0.10 * c for b, c in zip(broad, cells)], _flat(0), [min(1.0, c * 1.4) for c in cells],
            [0.26 + 0.12 * b for b in broad])


def _fabric():
    weave = [0.5 + 0.25 * math.sin(2 * math.pi * 64 * x / SIZE) + 0.25 * math.sin(2 * math.pi * 64 * y / SIZE) for y in range(SIZE) for x in range(SIZE)]
    broad = layers((2, 5, 5), (1, 23, 23), seed=33)
    return [0.78 + 0.12 * w + 0.10 * b for w, b in zip(weave, broad)], _flat(0), weave, _flat(0.03)


WEAR = {"worn": 0.55, "filthy": 1.0}
DIRT = (0.20, 0.155, 0.105)


@lru_cache(maxsize=1)
def _years() -> tuple:
    """Where it is stained, and where the finish is gone."""
    stain = [min(1.0, max(0.0, (v - 0.44) * 3.2)) for v in layers((4, 3, 3), (3, 7, 7), (2, 19, 19), (1, 60, 60), seed=91)]
    gone = [1.0 if v > 0.70 else 0.0 for v in layers((3, 6, 6), (3, 17, 17), (2, 47, 47), seed=92)]
    return stain, gone


def used(planes, height, gloss, level: float):
    """Years of use over a clean material: stains, a grey veil, and spots where the finish is gone."""
    stain, gone = _years()
    dirt = [level * (0.42 * s + 0.10) for s in stain]
    planes = [[(v * (1 - 0.22 * level * g)) * (1 - d) + c * d for v, d, g in zip(p, dirt, gone)] for p, c in zip(planes, DIRT)]
    return (planes, [h - 0.35 * level * g for h, g in zip(height, gone)], [v * (1 - 0.7 * level * max(s, g)) for v, s, g in zip(gloss, stain, gone)])


@dataclass(frozen=True)
class Recipe:
    paint: object
    metres: float      # what one tile of the texture covers
    depth: float       # relief in metres
    colour: str
    second: str        # mortar, grout, veins
    collision: str
    about: str
    shader: str = "normal_spec"


RECIPES = {
    "plaster": Recipe(_plaster, 2.0, 0.0012, "#d9d4c8", "#ffffff", "PLASTER_SOLID", "painted wall or ceiling"),
    "concrete": Recipe(_concrete, 3.0, 0.004, "#9b9a94", "#ffffff", "CONCRETE", "raw concrete, screed"),
    "brick": Recipe(_brick, 1.04, 0.010, "#a5593f", "#b9b2a6", "BRICK", "brick wall, 26 x 8.7 cm courses"),
    "tile": Recipe(_tiles(4, 0.006, 41), 1.2, 0.003, "#cfcdc6", "#8f8b83", "CERAMIC", "30 cm floor tiles"),
    "wall_tile": Recipe(_tiles(8, 0.004, 43), 1.2, 0.003, "#eef0ee", "#b9b9b4", "CERAMIC", "15 cm wall tiles, kitchens and bathrooms"),
    "checker": Recipe(_checker, 1.6, 0.002, "#e8e4da", "#22262b", "CERAMIC", "two-coloured 40 cm tiles"),
    "wood_floor": Recipe(_planks, 1.2, 0.003, "#a9744a", "#ffffff", "WOOD_SOLID_MEDIUM", "15 cm floor boards along the x axis"),
    "wood": Recipe(_wood, 1.2, 0.001, "#8a5a38", "#ffffff", "WOOD_SOLID_MEDIUM", "veneer for panels, doors, frames"),
    "carpet": Recipe(_carpet, 1.0, 0.004, "#5b6470", "#ffffff", "CARPET_SOLID", "short pile carpet"),
    "ceiling_tile": Recipe(_ceiling, 1.2, 0.006, "#e9e8e2", "#ffffff", "PLASTER_BRITTLE", "suspended ceiling, 60 cm panels"),
    "metal": Recipe(_metal, 1.0, 0.0005, "#b4b8bb", "#ffffff", "METAL_SOLID_MEDIUM", "brushed steel"),
    "sheet_metal": Recipe(_sheet, 1.0, 0.030, "#8d979c", "#ffffff", "METAL_CORRUGATED_IRON", "corrugated sheet, warehouses"),
    "marble": Recipe(_marble, 2.4, 0.0004, "#e9e6e0", "#7d7a78", "MARBLE", "polished stone"),
    "asphalt": Recipe(_asphalt, 2.0, 0.006, "#5a5b5d", "#ffffff", "TARMAC", "flat roofs, yards"),
    "paint": Recipe(_paint, 1.0, 0.0004, "#e4e1d8", "#ffffff", "WOOD_SOLID_SMALL", "painted skirting and frames"),
    "leather": Recipe(_leather, 0.6, 0.0012, "#6b3a2a", "#ffffff", "LEATHER", "upholstery of booths, sofas and stools"),
    "fabric": Recipe(_fabric, 0.4, 0.0008, "#8a8f94", "#ffffff", "CLOTH", "curtains, table cloths, mattresses"),
    "glass": Recipe(None, 1.0, 0.0, "#c9d8d4", "#ffffff", "GLASS_SHOOT_THROUGH", "clear window glass", "glass_env"),
    "light": Recipe(None, 1.0, 0.0, "#fff4e0", "#ffffff", "GLASS_OPAQUE", "glowing lamp cover", "emissivestrong"),
}


@dataclass(frozen=True)
class Look:
    """A surface with a decided look: hashable, one per distinct material of an interior."""
    key: str                 # base of the texture names
    shader: Shader
    size: tuple              # metres of one tile (u, v)
    collision: str
    recipe: str = ""
    colour: str = ""
    wear: str = ""           # worn, filthy
    images: tuple = ()       # (sampler, path, needs a flip) of the user's own files


def _hex(text: str) -> tuple[float, float, float]:
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(text).strip())
    if not m:
        raise ForgeError(f"{text!r} is not a colour", 'write it as "#a5553f"')
    return tuple(int(m[1][i:i + 2], 16) / 255 for i in (0, 2, 4))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def surface(spec, prefix: str, base: Path | None = None) -> Look:
    """A palette name ("brick", "brick #7a4030") or {"material", "colour", "size", "collision"}; own images as {"texture": "wall.png",
    "normal": "wall_n.png", "specular": "...", "size": 2, "collision": "BRICK", "shader": "..."}. Paths are relative to `base`."""
    if isinstance(spec, str):
        name, *words = spec.split() or [""]
        wear = next((w for w in words if w in WEAR), "")
        words = [w for w in words if w != wear]
        if len(words) > 1:
            raise ForgeError(f"cannot read the material {spec!r}", 'a name, a colour and how old it is: "plaster #8fa3b0 worn" (or filthy)')
        spec = {"material": name, **({"colour": words[0]} if words else {}), **({"wear": wear} if wear else {})}
    if not isinstance(spec, dict) or set(spec) - {"material", "colour", "color", "size", "collision", "texture", "normal", "specular", "shader", "wear"}:
        raise ForgeError(f"cannot read the material {spec!r}",
                         'write "brick", "plaster #8fa3b0", "plaster #8fa3b0 worn" or {"texture": "wall.png", "size": 2, "collision": "BRICK"}')
    if spec.get("texture"):
        return _own(spec, prefix, base or Path("."))
    name = str(spec.get("material", "")).lower()
    if name not in RECIPES:
        raise ForgeError(f"no built-in material {name!r}", "use one of " + ", ".join(RECIPES) + ', or your own image with {"texture": "wall.png"}')
    r = RECIPES[name]
    colour = spec.get("colour") or spec.get("color") or r.colour
    _hex(colour)
    tint = "" if colour.lower() == r.colour else "_" + colour.lstrip("#").lower()
    wear = str(spec.get("wear") or "")
    if wear and wear not in WEAR:
        raise ForgeError(f"no wear {wear!r}", "worn or filthy")
    wear = wear if r.paint else ""
    stem = f"{prefix}_{name}" + ("_" + wear if wear else "")
    maps = {"DiffuseSampler": f"{stem}{tint}_d"}
    if r.shader in ("normal_spec", "glass_env"):
        maps |= {"BumpSampler": f"{stem}_n", "SpecSampler": f"{stem}_s"}
    size = float(spec.get("size") or r.metres)
    collide = str(spec.get("collision") or r.collision).upper()
    material_id(collide)
    values = {"emissiveMultiplier": (6,)} if name == "light" else {"specularFalloffMult": (60,)} if r.shader == "normal_spec" else {}
    return Look(stem + tint, Shader.of(r.shader, maps, values), (size, size), collide, name, colour.lower(), wear)


def _own(spec: dict, prefix: str, base: Path) -> Look:
    images, maps = [], {}
    stem = f"{prefix}_{_slug(Path(spec['texture']).stem)}"
    for field_name, sampler, suffix in (("texture", "DiffuseSampler", "d"), ("normal", "BumpSampler", "n"), ("specular", "SpecSampler", "s")):
        if not spec.get(field_name):
            continue
        path = Path(spec[field_name])
        path = path if path.is_absolute() else base / path
        if not path.is_file():
            raise ForgeError(f"no image {spec[field_name]}", f"paths are read from {base}")
        flip = field_name == "normal" and not re.search(r"dx|directx", path.stem, re.IGNORECASE)
        images.append((sampler, str(path), flip))
        maps[sampler] = f"{stem}_{suffix}"
    default = {1: "default", 2: "normal", 3: "normal_spec"}[len(maps)] if "BumpSampler" in maps or len(maps) == 1 else "spec"
    shader = spec.get("shader") or default
    if shader not in SHADERS:
        raise ForgeError(f"no shader {shader}", "use one of " + ", ".join(SHADERS))
    size = spec.get("size") or 1.0
    size = tuple(float(c) for c in size) if isinstance(size, (list, tuple)) else (float(size), float(size))
    collide = str(spec.get("collision") or "CONCRETE").upper()
    material_id(collide)
    return Look(stem, Shader.of(shader, maps), size, collide, images=tuple(images))


# ---- files --------------------------------------------------------------------------------------------------------------

@lru_cache(maxsize=2)
def _shape(recipe: str) -> tuple:
    """A material before it gets its colour: the slow part, shared by all colours."""
    return RECIPES[recipe].paint()


def paint(recipe: str, colour: str, folder: Path, wear: str = "", only_colour: bool = False) -> dict[str, Path]:
    """The PNG files of one palette material: {"d", "n", "s"}. The last two are the same for every colour."""
    r = RECIPES[recipe]
    a, b = _hex(colour), _hex(r.second)
    if r.paint is None:
        out = {"d": png(folder / "d.png", [_flat(c) for c in (*a, 0.28 if recipe == "glass" else 1.0)][:4 if recipe == "glass" else 3])}
        if recipe == "glass":
            out["n"] = png(folder / "n.png", [_flat(0.5), _flat(0.5), _flat(1.0)])
            out["s"] = png(folder / "s.png", [_flat(0.9)] * 3)
        return out
    light, mix, height, gloss = _shape(recipe)
    planes = [[min(1.0, v * (p + (q - p) * m)) for v, m in zip(light, mix)] for p, q in zip(a, b)]
    if wear:
        planes, height, gloss = used(planes, height, gloss, WEAR[wear])
    if only_colour:
        return {"d": png(folder / "d.png", planes)}
    return {"d": png(folder / "d.png", planes), "n": png(folder / "n.png", normals(height, r.depth, r.metres)),
            "s": png(folder / "s.png", [gloss] * 3)}


def _cached(recipe: str, colour: str, wear: str = "") -> dict[str, Path]:
    """DDS files of a palette material, made once per PC."""
    folder = home() / "cache" / "surfaces" / f"{recipe}_{colour.lstrip('#')}{wear and '_' + wear}_v{VERSION}"
    done = folder / "done"
    if not done.is_file():
        twin = next((d.parent for d in folder.parent.glob(f"{recipe}_??????{wear and '_' + wear}_v{VERSION}/done")), None) if RECIPES[recipe].paint else None
        for kind, image in paint(recipe, colour, folder, wear, only_colour=twin is not None).items():
            rage.dds(image, folder, "BC3" if recipe == "glass" and kind == "d" else "BC5" if kind == "n" else "BC1", name=kind)
        for kind in "ns" if twin else "":
            shutil.copyfile(twin / f"{kind}.dds", folder / f"{kind}.dds")
        write_bytes(done, b"ok")
    return {p.stem: p for p in folder.glob("*.dds")}


def flip_green(image: Path, folder: Path) -> Path:
    """OpenGL style normal map to the game's."""
    exe = which("texconv")
    if not exe:
        raise ForgeError("the texture encoder is missing", "fivemforge setup texconv", next="fivemforge setup texconv")
    folder.mkdir(parents=True, exist_ok=True)
    r = run_proc([exe, "-nologo", "-y", "-inverty", "-ft", "png", "-m", 1, "-o", folder, image])
    out = next((p for p in folder.iterdir() if p.stem.lower() == image.stem.lower() and p.suffix.lower() == ".png"), None)
    if r["code"] or out is None:
        raise ForgeError(f"{image.name}: could not convert the normal map", "give a PNG, TGA or JPG")
    return out


def encode(looks, folder: Path) -> list[Texture]:
    """Every texture the looks use, as <folder>/<texture name>.dds."""
    folder = Path(folder)
    out: dict[str, Path] = {}
    for look in looks:
        names = dict(look.shader.textures)
        if look.images:
            for sampler, path, flip in look.images:
                name, src = names[sampler], Path(path)
                if name in out:
                    continue
                if flip:
                    key = hashlib.sha256(src.read_bytes()).hexdigest()[:16]
                    src = flip_green(src, home() / "cache" / "surfaces" / f"flip_{key}")
                alpha = SHADERS[look.shader.name][1] != 0
                out[name] = rage.dds(src, folder, "BC5" if sampler == "BumpSampler" else "BC3" if alpha else "BC1", name=name)
            continue
        made = _cached(look.recipe, look.colour, look.wear)
        for name in names.values():
            if name not in out:
                folder.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(made[name.rsplit("_", 1)[1]], folder / f"{name}.dds")
                out[name] = folder / f"{name}.dds"
    return [Texture(n, p) for n, p in out.items()]

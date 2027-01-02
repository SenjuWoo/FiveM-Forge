"""How a finished vehicle looks in the game: pictures with everything the game mixes in, and the faults that can be counted.

show(Path("stream/viper.yft"), Path("viper.png"), paint="1f6f4a")   -> {"picture", "findings", ...}
faults(Path("stream/viper_hi.yft"))                                 -> [{"problem", "fix"}]

Both read the finished files. The scene in Blender, or the picture of the model it was made from, shows none of these faults.
"""

from __future__ import annotations

import cmath
import math
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

from .. import blend, pictures, place, rage, vanilla
from ..util import ForgeError
from . import data
from .measure_look import rows, shader_of
from .reshape import Files

SHEET = "vehicle_generic_glasswindows2"
# what is clear on that picture, v from above; between the shapes it is black and lets nothing through
CLEAR = (
    ((0.03, 0.06), (0.15, 0.03), (0.48, 0.01), (0.80, 0.03), (0.95, 0.06), (0.84, 0.38), (0.14, 0.38)),  # windscreen
    ((0.11, 0.44), (0.51, 0.44), (0.51, 0.80), (0.03, 0.80)),  # left half of a rear window
    ((0.04, 0.83), (0.24, 0.83), (0.24, 0.98), (0.03, 0.98)),  # two corner panes
    ((0.25, 0.84), (0.48, 0.84), (0.48, 0.99), (0.26, 0.99)),
    ((0.55, 0.87), (0.96, 0.95), (0.96, 0.99), (0.52, 0.99)),
    ((0.84, 0.80), (0.98, 0.80), (0.98, 0.91), (0.84, 0.91)),
)
# Limits the cars of the game keep, held against 75 of them. Some have a pane wholly on a dark place on purpose, or two lamps of a bumper that
# always burn: what gives a converted car away is that its panes lie half on the glass and half beside it.
BESIDE = (0.05, 0.76)
DULL = 0.62  # of the shade the game's cars have on average
JUDGED = ("vehicle_paint1", "vehicle_paint3", "vehicle_paint4", "vehicle_mesh", "vehicle_interior2", "vehicle_detail2", "vehicle_shuts", "vehicle_tire")
PANELS = re.compile(r"boot|bonnet")
# Pictures that lie once over a whole car, or nearly: {shader: (the UV map that carries it, turns per metre on the game's cars, the picture)}.
# vehicle_paint1 reads the dirt from the second map, the later paints from the first. One car of the 75 has a tiling there, too: faction2.
ONCE = {
    "vehicle_paint1": ("TexCoord1", 0.26, "dirt"),
    "vehicle_paint3": ("TexCoord0", 0.25, "dirt"),
    "vehicle_paint4": ("TexCoord0", 0.25, "dirt"),
    "vehicle_shuts": ("TexCoord0", 0.69, "door frame"),
}
OFTEN = 5
GLOWING = {"headlight_l": 1, "headlight_r": 2, "taillight_l": 3, "taillight_r": 4}  # bone -> number of its lamp
SMEARED = 0.6  # all 57 tyres of the measured cars have 0.9 and more, of 936 models of the game one motorbike and one helicopter have less
FAR = 0.12  # metres from the bone to what shines: 97 of 100 cars of the game stay below 0.09


def _inside(u: float, v: float) -> bool:
    for shape in CLEAR:
        hit = False
        for (x1, y1), (x2, y2) in zip(shape, (*shape[1:], shape[0])):
            if (y1 > v) != (y2 > v) and u < (x2 - x1) * (v - y1) / (y2 - y1) + x1:
                hit = not hit
        if hit:
            return True
    return False


def _area(a, b, c) -> float:
    (x, y, z), (p, q, r) = ([j - i for i, j in zip(a, k)] for k in (b, c))
    return ((y * r - z * q) ** 2 + (z * p - x * r) ** 2 + (x * q - y * p) ** 2) ** 0.5 / 2


def counted(xml: Path) -> dict:
    """{"panes": {bone: share of its area that lies on glass}, "always_on": [bones], "shade": {shader: mean},
    "turns": {shader: how often a picture of ONCE comes back on a metre}, "glow": {bone of a lamp: metres to its lens},
    "tyre_dirt": how closely the dirt follows the tyres} of a model as XML."""
    root = ET.parse(xml).getroot()
    drawable = root if (own := root.find("Drawable")) is None else own
    bones = [(b.findtext("Name") or "").lower() for b in drawable.findall("Skeleton/Bones/Item")]
    shaders = [
        ((s.findtext("Name") or "").lower(), (s.findtext("Parameters/Item[@name='DiffuseSampler']/Name") or "").lower())
        for s in drawable.findall("ShaderGroup/Shaders/Item")
    ]
    panes, shade, turns, always, lit, tyres = (*(defaultdict(lambda: [0.0, 0.0]) for _ in range(3)), set(), defaultdict(list), [])
    for geometry in root.iterfind(".//DrawableModelsHigh/Item/Geometries/Item"):
        shader, sheet = shaders[shader_of(geometry)]
        uv = ONCE[shader][0] if shader in ONCE else "TexCoord0"
        corners = [(v["Position"], v.get(uv, ()), v.get("Colour0", ()), bone) for v, bone in rows(geometry, bones)]
        for _, _, colour, bone in corners:
            if colour:
                shade[shader][0] += colour[0]
                shade[shader][1] += 1
                if shader == "vehicle_lightsemissive" and not colour[3] and PANELS.match(bone):
                    always.add(bone)
        if shader == "vehicle_lightsemissive" and corners and corners[0][2]:
            index = list(map(int, (geometry.findtext("IndexBuffer/Data") or "").split()))
            for three in zip(*(index[k::3] for k in range(3))):
                lit[round(corners[three[0]][2][3])].append([sum(corners[k][0][i] for k in three) / 3 for i in range(3)])
        if shader == "vehicle_tire" and "tyrewall" in sheet and (dirt := tyre_dirt(geometry)) is not None:
            tyres.append(dirt)
        glass = shader == "vehicle_vehglass" and sheet == SHEET
        if not glass and (shader not in ONCE or not corners or not corners[0][1]):
            continue
        index = list(map(int, (geometry.findtext("IndexBuffer/Data") or "").split()))
        for i in range(0, len(index), 3):
            a, b, c = (corners[k] for k in index[i : i + 3])
            size = _area(a[0], b[0], c[0])
            if not glass:
                turned = _area(*((*x[1], 0) for x in (a, b, c)))
                if turned == turned:  # some cars of the game have vertices without numbers there
                    turns[shader][0] += turned
                    turns[shader][1] += size
                continue
            row = panes[a[3] or "body"]
            row[0] += size * _inside(*(sum(x[1][k] for x in (a, b, c)) / 3 for k in (0, 1)))
            row[1] += size
    return {
        "panes": {k: round(on / size, 2) for k, (on, size) in sorted(panes.items()) if size > 0.01},
        "always_on": sorted(always),
        "shade": {k: round(total / n) for k, (total, n) in sorted(shade.items()) if n},
        "turns": {k: round((on / size) ** 0.5, 2) for k, (on, size) in sorted(turns.items()) if size > 0.01},
        "glow": glowing(drawable, lit),
        **({"tyre_dirt": round(min(tyres), 2)} if tyres else {}),
    }


def _places(drawable: ET.Element) -> dict[str, list[float]]:
    """{bone: where it stands on the car}"""
    out, in_order = {}, []
    for b in drawable.findall("Skeleton/Bones/Item"):
        at, above = b.find("Translation"), b.find("ParentIndex")
        own = [float(at.get(k, "0")) if at is not None else 0.0 for k in "xyz"]
        up = int(above.get("value", "-1")) if above is not None else -1
        in_order.append([x + y for x, y in zip(own, in_order[up])] if 0 <= up < len(in_order) else own)
        out[(b.findtext("Name") or "").lower()] = in_order[-1]
    return out


def _around(corners: list[tuple]) -> tuple[float, float]:
    """How closely the (first, second) UV map of a side wall runs around the middle of the picture as the tyre runs around its axle, 0 to 1."""
    out = []
    for k in (1, 2):
        spin = [cmath.phase(complex(c[k][0] - 0.5, c[k][1] - 0.5)) for c in corners]
        out.append(max(abs(sum(cmath.exp(1j * (c[0] + way * s)) for c, s in zip(corners, spin))) / len(corners) for way in (1, -1)))
    return out[0], out[1]


def tyre_dirt(geometry: ET.Element) -> float | None:
    """How closely the dirt follows the side wall of a tyre, 0 to 1. None: no tyre on the shared picture. What stays inside the ring of the side
    wall, or lies on a single spot, is even dirt in any order. A picture repeats: a map one turn further is the same place."""
    found = [(v["Position"], v["Normal"], *([x % 1 for x in v[k]] for k in ("TexCoord0", "TexCoord1"))) for v, _ in rows(geometry, []) if "TexCoord1" in v and "Normal" in v]
    if not found:
        return None
    y, z = ((min(c[0][k] for c in found) + max(c[0][k] for c in found)) / 2 for k in (1, 2))
    far = 0.6 * max(math.hypot(c[0][1] - y, c[0][2] - z) for c in found)
    wall = [
        (math.atan2(p[2] - z, p[1] - y), a, b)
        for p, n, a, b in found
        if abs(n[0]) > 0.5 and 0.33 < math.hypot(a[0] - 0.5, a[1] - 0.5) < 0.5 and math.hypot(p[1] - y, p[2] - z) > far
    ]
    first, second = _around(wall) if len(wall) > 30 else (0, 0)
    if first <= 0.9:
        return None
    places = Counter((round(b[0], 2), round(b[1], 2)) for _, _, b in wall)
    spread = [b for _, _, b in wall if places[round(b[0], 2), round(b[1], 2)] < 0.1 * len(wall)]
    beside = sum(not 0.31 < math.hypot(b[0] - 0.5, b[1] - 0.5) < 0.51 for b in spread)
    return second if beside > 0.1 * len(wall) else 1.0


def glowing(drawable: ET.Element, lit: dict[int, list]) -> dict[str, float]:
    """{bone of a lamp: metres to the nearest triangle that shines with its number}. lit: the middles of the shining triangles by number."""
    at = _places(drawable)
    return {k: round(min(math.dist(at[k], x) for x in lit[n]), 3) for k, n in GLOWING.items() if k in at and lit.get(n)}


def judged(found: dict) -> list[dict]:
    """The faults in what was counted, held against the cars of the game."""
    out = []
    usual = data.table("look")["shaders"]
    dark = [k for k, share in found["panes"].items() if BESIDE[0] < share < BESIDE[1]]
    if len(dark) > 1:
        out.append(
            {
                "problem": f"black bars on the glass of {', '.join(dark)}: the panes lie on the shared picture beyond the shapes of glass",
                "fix": "make the car again from its model with this version, or put each pane inside one shape: fivemforge guide vehicle-model#glass-lamps-and-shade",
            }
        )
    if found["always_on"]:
        out.append(
            {
                "problem": f"lamps on {', '.join(found['always_on'])} burn day and night: their number is 0",
                "fix": "the alpha of the vertex colour holds the number: fivemforge data vehicle-lamps",
            }
        )
    dull = [f"{k} {v} instead of {usual[k][1]}" for k, v in found["shade"].items() if k in JUDGED and v < DULL * usual[k][1]]
    if dull:
        out.append(
            {
                "problem": f"darker than the cars of the game: {', '.join(dull)} (red of the vertex colour, 0 to 255)",
                "fix": "the game multiplies it into every picture: lift it to about that value, and keep less than 130 out of it",
            }
        )
    beside = [f"{k} {v:.2f} m" for k, v in found.get("glow", {}).items() if v > FAR]
    if beside:
        out.append(
            {
                "problem": f"the glow of a lamp stands beside it: {', '.join(beside)} from the bone to what shines there",
                "fix": "the game draws it at the bone: put the bone in the middle of the lens. A car made from a model: vehicle new once more, "
                "with --parts naming the lens itself as headlight_l",
            }
        )
    if found.get("tyre_dirt", 1) < SMEARED:
        out.append(
            {
                "problem": "the dirt lies smeared on the tyres as soon as the car is a little dirty: their second UV map does not run around the wheel",
                "fix": "vehicle_tire reads the dirt through the second map: make it the same as the first. A car made from a model: vehicle new once more",
            }
        )
    for shader, often in found.get("turns", {}).items():
        uv, usual_turns, what = ONCE[shader]
        if often > OFTEN * usual_turns:
            out.append(
                {
                    "problem": f"stripes on {shader}: its {what} picture comes back {often:g} times on a metre, on the game's cars {usual_turns:g} times",
                    "fix": f"{shader} reads it from UV map {uv[-1]}: lay that map once over the whole car. A tiling belongs there on no car",
                }
            )
    return out


def colour(text: str, what: str) -> list[float]:
    """#1f6f4a or 31,111,74 as the three parts a renderer wants."""
    m = re.fullmatch(r"#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})", text.strip().lower())
    parts = [int(x, 16) for x in m.groups()] if m else [int(x) for x in re.findall(r"\d+", text)]
    if len(parts) != 3 or max(parts) > 255:
        raise ForgeError(f"{what} {text!r} is no colour", f"{what} 1f6f4a, or three numbers from 0 to 255: {what} 31,111,74")
    return [(x / 255) ** 2.2 for x in parts]


def _shared(room: Path, wanted: set[str]) -> dict[str, Path]:
    """The pictures all vehicles share, out of the installed game."""
    if not vanilla.ready():
        return {}
    books = {t["at"] for name in ("vehshare",) if (t := vanilla.file(name, "ytd"))}
    for texture in sorted(wanted):
        names = [n for n in vanilla.dictionaries_with(texture) if n.startswith("vehicle")]
        books |= {t["at"] for n in names[:1] if (t := vanilla.file(n, "ytd"))}
    for i, book in enumerate(place.fetch(sorted(books)).values()):
        rage.get_textures(book, room / f"shared{i}")
    return {f.stem.lower(): f for f in sorted(room.rglob("*.dds"))}


def show(yft: Path, target: Path, paint: str = "b01217", paint2: str = "15181c", ytd: Path | None = None, force: bool = False) -> dict:
    """Nine pictures of a finished vehicle on one sheet, by day and with its lamps on, and what is wrong with its look."""
    files = Files(yft, ytd)
    target = pictures.claim(Path(target), force)
    job = {"paint": colour(paint, "--paint"), "paint2": colour(paint2, "--paint2")}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="forge-look-") as td:
        room = Path(td)
        wanted = [f for f in (files.main, files.hi, files.ytd) if f]
        plain = dict(zip(wanted, rage.legacy_copies(wanted, room / "gen8")))
        for f in (files.main, files.hi):
            if f:
                rage.to_xml(plain[f], room / f"{f.name}.xml", tex=room / f.stem)
        if files.ytd:
            rage.get_textures(plain[files.ytd], room / "own")
        own = {f.stem.lower(): f for where in (room / files.name, room / f"{files.name}_hi", room / "own") for f in sorted(where.rglob("*.dds"))}
        near = room / f"{(files.hi or files.main).name}.xml"
        asked = {n.lower() for n in re.findall(r'name="(?:Diffuse|PlateBg|Dirt|Spec)Sampler"[^>]*>\s*<Name>([^<]+)</Name>', near.read_text("utf-8-sig"))}
        shared = _shared(room / "game", asked - own.keys())
        said = blend.run(
            "vehicle_show.py",
            {**job, "folder": str(room), "name": files.name, "picture": str(target.resolve()), "pictures": {k: str(v) for k, v in {**shared, **own}.items()}},
        )
        found = counted(near)
    pictures.sign(target)
    drawn_by_game = [w for w in said["without_picture"] if w.startswith("script_rt")]
    missing = [w for w in said["without_picture"] if w not in drawn_by_game]
    return {
        "picture": str(target),
        "findings": judged(found),
        "glass": found["panes"],
        **({"pink_in_the_picture": missing} if missing else {}),
        **({} if shared or not missing else {"note": "the shared pictures of the game are missing: fivemforge vanilla index reads them from your GTA V"}),
    }


def of_the_game(name: str, room: Path) -> Path:
    """The files of a vehicle of the installed game, copied into `room`. -> its .yft"""
    if not vanilla.ready():
        raise ForgeError("the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index")
    found = [t["at"] for stem, kind in ((name, "yft"), (f"{name}_hi", "yft"), (name, "ytd")) if (t := vanilla.file(stem, kind))]
    for at, file in place.fetch(found).items():
        shutil.copyfile(file, room / at.rsplit("/", 1)[-1].lower())
    return room / f"{name}.yft"


def faults(hi: Path) -> list[dict]:
    """The same findings without a picture."""
    with tempfile.TemporaryDirectory(prefix="forge-look-") as td:
        plain = rage.legacy_copies([Path(hi)], Path(td) / "gen8")[0]
        rage.to_xml(plain, xml := Path(td) / f"{Path(hi).name}.xml")
        return judged(counted(xml))


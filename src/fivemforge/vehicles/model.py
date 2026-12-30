"""What is inside a vehicle's .yft and .ytd: skeleton, panels, LODs, collision, glass, wheels, materials, textures.

    m = read("sultan.yft")            # Model, from the converter's XML
    problems(m, "VEHICLE_TYPE_CAR", hi=read("sultan_hi.yft"), ytd=textures("sultan.ytd"))
    report(...)                       # the short JSON of `vehicle model`

The yardstick is measured: knowledge/data/vehicle_models.json holds which bones the game's 935 vehicles have and how many triangles each class spends.
"""

from __future__ import annotations

import math
import re
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .. import rage
from ..util import ForgeError
from . import data

LODS = {"DrawableModelsHigh": "high", "DrawableModelsMedium": "medium", "DrawableModelsLow": "low", "DrawableModelsVeryLow": "very_low"}
PAINT = {1: "primary", 2: "secondary", 3: "pearl", 4: "wheel", 5: "no paint, scorches", 6: "interior trim", 7: "dashboard"}
# bones without which a type does not work, whatever the statistics say about the rest
NEEDED = {
    "VEHICLE_TYPE_CAR": ("chassis", "chassis_dummy", "bodyshell", "engine", "wheel_lf", "wheel_rf", "wheel_lr", "wheel_rr", "seat_dside_f"),
    "VEHICLE_TYPE_BIKE": ("chassis", "chassis_dummy", "bodyshell", "engine", "wheel_lf", "wheel_lr", "seat_f", "handlebars", "forks_u"),
    "VEHICLE_TYPE_QUADBIKE": ("chassis", "chassis_dummy", "bodyshell", "engine", "wheel_lf", "wheel_lr", "handlebars"),
    "VEHICLE_TYPE_HELI": ("chassis", "chassis_dummy", "bodyshell", "rotor_main", "rotor_rear", "seat_dside_f"),
    "VEHICLE_TYPE_PLANE": ("chassis", "chassis_dummy", "bodyshell", "wheel_lf", "seat_dside_f"),
    "VEHICLE_TYPE_BOAT": ("chassis", "chassis_dummy", "bodyshell", "engine", "static_prop", "seat_dside_f"),
    "VEHICLE_TYPE_TRAILER": ("chassis", "chassis_dummy", "bodyshell", "attach_male", "wheel_lr", "wheel_rr"),
}
LIMITED = re.compile(r"(door_.*|bonnet|boot)$")


@dataclass
class Model:
    name: str
    path: Path
    bones: dict[str, dict] = field(default_factory=dict)  # name -> {pos, flags, index}
    lods: dict[str, dict] = field(default_factory=dict)  # lod -> {triangles, vertices}
    shaders: list[dict] = field(default_factory=list)  # {name, textures{sampler: texture}, paint, triangles}
    children: list[dict] = field(default_factory=list)  # physics parts: {bone, mass, collision, materials, triangles}
    limits: set[int] = field(default_factory=set)
    glass: int = 0
    mass: float = 0.0
    wheel: dict | None = None
    box: tuple = ()
    near: list[float] = field(default_factory=list)  # lowest and highest corner of the closest level
    layers: dict[str, int] = field(default_factory=dict)  # vertices with a colour layer, a second UV map
    bones_used: dict[str, int] = field(default_factory=dict)  # bone -> vertices of the close model that hang on it
    lost_colour: int = 0  # geometries without a colour layer

    @property
    def triangles(self) -> int:
        return sum(x["triangles"] for x in self.lods.values())


def _v(node, tag: str, default: float = 0.0) -> float:
    n = node.find(tag)
    return float(n.get("value", default)) if n is not None else default


def _xyz(node, tag: str) -> tuple[float, float, float]:
    n = node.find(tag)
    return tuple(float(n.get(k, 0)) for k in "xyz") if n is not None else (0.0, 0.0, 0.0)


def read(path) -> Model:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no file {path}", "check the path")
    kind = rage.header(path)["kind"]
    if kind != "yft":
        raise ForgeError(
            f"{path.name} is {kind}, not a vehicle model",
            "escrowed files can only be read by the game: ask the author for the open version" if "escrow" in kind else "a vehicle model is a .yft",
        )
    with tempfile.TemporaryDirectory() as td:
        xml = Path(td) / (path.name + ".xml")
        rage.to_xml(path, xml)
        return parse(xml, path)


def parse(xml: Path, path: Path) -> Model:
    root = ET.parse(xml).getroot()
    if root.tag != "Fragment":
        raise ForgeError(f"{path.name} holds a <{root.tag}>, not a vehicle fragment", "a vehicle model is a .yft")
    m = Model((root.findtext("Name") or path.stem).removeprefix("pack:/"), path)
    main = root.find("Drawable")
    if main is None:
        raise ForgeError(f"{path.name} has no drawable", "export it again")
    m.box = _xyz(main, "BoundingBoxMin"), _xyz(main, "BoundingBoxMax")
    order = []
    parents = []
    for b in main.findall("Skeleton/Bones/Item"):
        parents.append(int(_v(b, "ParentIndex", -1)))
        pos = _xyz(b, "Translation")
        up = m.bones[order[parents[-1]]]["pos"] if parents[-1] >= 0 else (0, 0, 0)
        name = (b.findtext("Name") or "").lower()
        order.append(name)
        m.bones[name] = {"pos": tuple(round(a + c, 4) for a, c in zip(pos, up)), "tag": int(_v(b, "Tag")), "flags": b.findtext("Flags") or ""}
    m.limits = {int(_v(i, "BoneId")) for part in ("RotationLimits", "TranslationLimits") for i in main.findall(f"Joints/{part}/Item")}
    for s in main.findall("ShaderGroup/Shaders/Item"):
        tex, paint = {}, None
        for p in s.findall("Parameters/Item"):
            if p.get("type") == "Texture" and p.findtext("Name"):
                tex[p.get("name")] = p.findtext("Name").lower()
            elif (p.get("name") or "").lower() == "matdiffusecolor":
                paint = (float(p.get("x", 0)), float(p.get("y", 0)))
        m.shaders.append(
            {"name": s.findtext("Name") or "", "textures": tex, "paint": int(paint[1]) if paint and paint[0] == 2 else None, "triangles": 0}
        )
    for tag, lod in LODS.items():
        rows = main.findall(f"{tag}/Item")
        if rows:
            m.lods[lod] = _count(m, rows, order, lod == "high")
    if m.near:  # the box in the file may count the wheels that are drawn into the farthest level
        m.box = tuple(m.near[:3]), tuple(m.near[3:])
    physics = root.find("Physics/LOD1")
    if physics is not None:
        tags = {b["tag"]: n for n, b in m.bones.items()}
        m.mass = _v(physics, "Archetype/Mass")
        bounds = physics.findall("Archetype/Bounds/Children/Item")
        for i, c in enumerate(physics.findall("Children/Item")):
            bone = tags.get(int(_v(c, "BoneTag")), "?")
            b = bounds[i] if i < len(bounds) else None
            m.children.append(
                {
                    "bone": bone,
                    "mass": _v(c, "PristineMass"),
                    "collision": b.get("type") if b is not None else None,
                    "materials": sorted(
                        {(x.findtext("Type") or x.get("value") or "?") if x.find("Type") is None else _type(x) for x in b.findall("Materials/Item")}
                        or {str(int(_v(b, "MaterialIndex")))}
                    )
                    if b is not None
                    else [],
                }
            )
            if bone.startswith("wheel_") and m.wheel is None and c.find("Drawable/DrawableModelsHigh/Item") is not None:
                low, high = _xyz(c, "Drawable/BoundingBoxMin"), _xyz(c, "Drawable/BoundingBoxMax")
                rows = c.findall("Drawable/DrawableModelsHigh/Item")
                m.wheel = {
                    "bone": bone,
                    "radius": round((high[2] - low[2]) / 2, 4),
                    "width": round(high[0] - low[0], 4),
                    "triangles": sum(_indices(g) // 3 for r in rows for g in r.findall("Geometries/Item")),
                }
    m.glass = len(root.findall("VehicleGlassWindows/Window")) + len(root.findall("GlassWindows/Item"))
    return m


def gauges(now: str, *models) -> str | None:
    """The dashboardType the model was made for, when `now` is another one: the game draws the needles into a texture named after the type."""
    shown = {t for m in models if m for s in m.shaders for t in s["textures"].values() if t.startswith("script_rt_")}
    styles = data.table("dials")["styles"]
    if now not in styles or styles[now]["texture"] in shown:
        return None
    return next((k for k, v in styles.items() if v["texture"] in shown), None)


def extent(xml: Path) -> tuple | None:
    """Lowest and highest corner of a model as the converter writes it."""
    main = ET.parse(xml).getroot().find("Drawable")
    return None if main is None else (_xyz(main, "BoundingBoxMin"), _xyz(main, "BoundingBoxMax"))


def _type(x) -> str:
    n = x.find("Type")
    return n.get("value") or (n.text or "").strip()


def _indices(g) -> int:
    text = g.findtext("IndexBuffer/Data")
    return len(text.split()) if text else 0


def _count(m: Model, rows, order: list[str], deep: bool) -> dict:
    out = {"triangles": 0, "vertices": 0}
    for row in rows:
        rigid = order[int(_v(row, "BoneIndex"))] if _v(row, "HasSkin") == 0 and order else None
        for g in row.findall("Geometries/Item"):
            tris = _indices(g) // 3
            text = (g.findtext("VertexBuffer/Data") or g.findtext("VertexBuffer/Data2") or "").strip()
            lines = text.split("\n") if text else []
            out["triangles"] += tris
            out["vertices"] += len(lines)
            shader = int(_v(g, "ShaderIndex"))
            if not deep:
                continue
            if shader < len(m.shaders):
                m.shaders[shader]["triangles"] += tris
            layout = g.find("VertexBuffer/Layout")
            names = [x.tag for x in layout] if layout is not None else []
            if "Colour0" not in names:
                m.lost_colour += 1
            m.layers[f"uv{sum(n.startswith('TexCoord') for n in names)}"] = m.layers.get(
                f"uv{sum(n.startswith('TexCoord') for n in names)}", 0
            ) + len(lines)
            if "Position" in names and lines:
                at, home = _column(names, "Position"), m.bones[rigid]["pos"] if rigid else (0, 0, 0)
                for i, column in enumerate(zip(*(line.split()[at : at + 3] for line in lines))):
                    column = [float(v) + home[i] for v in column]
                    m.near = m.near or [math.inf] * 3 + [-math.inf] * 3
                    m.near[i], m.near[i + 3] = min(m.near[i], *column), max(m.near[i + 3], *column)
            if rigid is not None:
                m.bones_used[rigid] = m.bones_used.get(rigid, 0) + len(lines)
            elif "BlendIndices" in names and lines:
                at = _column(names, "BlendIndices")
                ids = [int(x) for x in (g.findtext("BoneIDs") or "").replace(",", " ").split()]
                for index, n in Counter(line.split()[at] for line in lines).items():
                    i = int(index)
                    bone = ids[i] if i < len(ids) else i
                    if bone < len(order):
                        m.bones_used[order[bone]] = m.bones_used.get(order[bone], 0) + n
    return out


WIDTH = {"Position": 3, "Normal": 3, "Tangent": 4, "Colour": 4, "Blend": 4, "TexCoord": 2}


def _column(names: list[str], want: str) -> int:
    at = 0
    for n in names:
        if n == want:
            return at
        at += next(w for k, w in WIDTH.items() if n.startswith(k))
    return at


# ---- textures ----------------------------------------------------------------------------------------------------


def textures(path) -> dict[str, dict]:
    """{name: {width, height, format, mips}} of a texture dictionary."""
    with tempfile.TemporaryDirectory() as td:
        xml = Path(td) / (Path(path).name + ".xml")
        rage.to_xml(path, xml)
        root = ET.parse(xml).getroot()
    out = {}
    for t in root.iter("Item"):
        if t.findtext("Name") and t.find("Width") is not None:
            out[t.findtext("Name").lower()] = {
                "width": int(_v(t, "Width")),
                "height": int(_v(t, "Height")),
                "format": (t.findtext("Format") or "").replace("D3DFMT_", ""),
                "mips": int(_v(t, "MipLevels", 1)),
            }
    return out


# ---- judging -----------------------------------------------------------------------------------------------------------


def type_of(m: Model) -> str:
    """Best guess of the vehicle type from the skeleton."""
    has = m.bones.keys()
    for bones, kind in (
        (("rotor_main",), "HELI"),
        (("attach_male",), "TRAILER"),
        (("aileron_l",), "PLANE"),
        (("rudder", "elevator_l"), "PLANE"),
        (("static_prop",), "BOAT"),
        (("handlebars", "wheel_rf"), "QUADBIKE"),
        (("handlebars",), "BIKE"),
    ):
        if all(b in has for b in bones):
            return "VEHICLE_TYPE_" + kind
    return "VEHICLE_TYPE_CAR"


def liveries(m: Model, ytd: dict | None) -> dict:
    """The livery texture the paint samples and which numbered ones exist."""
    signs = [t for s in m.shaders for t in s["textures"].values() if re.search(r"_sign_\d+$", t)]
    out: dict = {"sampler": signs[0] if signs else None}
    if signs:
        prefix = re.sub(r"\d+$", "", signs[0])
        numbers = sorted(int(t[len(prefix) :]) for t in ytd or {} if t.startswith(prefix) and t[len(prefix) :].isdigit())
        out["prefix"], out["count"] = prefix, len(numbers)
        if numbers and numbers != list(range(1, len(numbers) + 1)):
            out["gap"] = f"numbers are {numbers}: the game counts from 1 without gaps"
    return out


def problems(
    m: Model,
    vtype: str,
    vclass: str = "",
    hi: Model | None = None,
    ytd: dict | None = None,
    hi_ytd: dict | None = None,
    parents=(),
    more_textures=frozenset(),
    dials: str = "",
) -> list[dict]:
    """`parents` = dictionaries above its own (txdRelationships), `more_textures` = what custom ones of these hold, `dials` = dashboardType."""
    out: list[dict] = []

    def say(level, what, fix=""):
        out.append({"level": level, "problem": what, **({"fix": fix} if fix else {})})

    known = data.table("models")["bones"].get(vtype, {}).get("bones", {})
    missing = [b for b in NEEDED.get(vtype, ()) if b not in m.bones]
    if missing:
        say("error", f"bones missing: {', '.join(missing)}", "the name decides: a bone called Wheel_LF1 is not wheel_lf")
    if "extra_10" in m.bones:
        say("warning", "bone extra_10: every car of the game writes it extra_ten", "rename the bone")
    odd = [
        b
        for b in m.bones
        if b not in known
        and re.fullmatch(r"(door|wheel|seat|window|handle|headlight|taillight|brakelight|indicator)\w*", b)
        and b not in _all_bones()
    ]
    if odd:
        say("warning", f"bones no game vehicle has: {', '.join(sorted(odd)[:6])}", "compare the spelling with a game vehicle of this type")
    usual = [b for b, pct in known.items() if pct >= 80 and b not in m.bones and b not in missing and not b.startswith("wheelmesh")]
    if usual:
        say("info", f"most vehicles of this type also have: {', '.join(usual[:14])}" + (f" and {len(usual) - 14} more" if len(usual) > 14 else ""))
    if not m.children:
        say("error", "no collision: it falls through the ground", "export one bound composite with a collision per moving part")
    elif not any(c["bone"] == "chassis" and c["collision"] for c in m.children):
        say("error", "the chassis has no collision", "add a collision linked to the chassis bone")
    wheels = [b for b in m.bones if re.fullmatch(r"wheel_[lr][frm]\d?", b)]
    if wheels and vtype in ("VEHICLE_TYPE_CAR", "VEHICLE_TYPE_BIKE", "VEHICLE_TYPE_QUADBIKE", "VEHICLE_TYPE_TRAILER"):
        solid = {c["bone"] for c in m.children}
        bare = [w for w in wheels if w not in solid]
        if bare:
            say("error", f"wheels without collision: {', '.join(bare)}", "each wheel bone needs a disc or cylinder bound")
        if m.wheel is None:
            say("error", "no wheel mesh", "the mesh of the left front wheel has to be a physics child of wheel_lf, not part of the body")
        used = [w for w in wheels if m.bones_used.get(w)]
        if used and m.wheel:
            say("warning", f"body geometry hangs on {', '.join(used)}: double wheels", "keep the wheel only as the wheel_lf child")
    for name in [b for b in m.bones if LIMITED.fullmatch(b)]:
        if m.bones[name]["tag"] not in m.limits and m.bones_used.get(name):
            say("warning", f"{name} has no hinge limit: it stays shut or spins freely", "copy the limits of a game vehicle's door")
    high = m.lods.get("high")
    if not high or not high["triangles"]:
        say(
            "error",
            "the .yft has no high detail level: the car is invisible beyond the closest range",
            "the .yft needs High to VeryLow; only the closest model belongs into _hi",
        )
    else:
        before = high
        for lod in ("medium", "low", "very_low"):
            now = m.lods.get(lod)
            if not now or not now["triangles"]:
                say("warning", f"no {lod} level: the car vanishes at that distance", "fivemforge vehicle model <source> builds the levels")
                continue
            if now["triangles"] > 0.85 * before["triangles"] and now["triangles"] > 1500:
                say(
                    "warning",
                    f"{lod} has {now['triangles']} triangles, {now['triangles'] * 100 // before['triangles']} % of the level above",
                    "a level should have at most half of the one before",
                )
            if before["triangles"] > 1500 and now["triangles"] < before["triangles"] // 50:
                say(
                    "warning",
                    f"{lod} has {now['triangles']} triangles, the level above {before['triangles']}: most of the car is missing there, it vanishes at that distance",
                    "build the levels from the closest one again: fivemforge vehicle new makes them from a mesh",
                )
            before = now
        budget = data.table("models")["budgets"].get(vclass or "VC_SPORT") or {}
        for lod, amount in (
            ("high", high["triangles"]),
            ("hi", hi.lods.get("high", {}).get("triangles", 0) if hi else 0),
            ("medium", m.lods.get("medium", {}).get("triangles", 0)),
            ("low", m.lods.get("low", {}).get("triangles", 0)),
            ("very_low", m.lods.get("very_low", {}).get("triangles", 0)),
        ):
            if budget.get(lod) and amount > 3 * budget[lod][1]:
                say("warning", f"{lod}: {amount} triangles; the game's heaviest vehicles of this class have {budget[lod][1]}", "reduce the mesh")
    if hi:
        lost = [b for b in m.bones if b not in hi.bones]
        more = [b for b in hi.bones if b not in m.bones]
        if lost or more:
            say("error", f"the _hi file has another skeleton ({', '.join((lost + more)[:5])})", "export both files from the same scene")
    paints = {s["paint"] for s in m.shaders if "paint" in s["name"]}
    if any("paint" in s["name"] for s in m.shaders) and 1 not in paints:
        say(
            "warning",
            "no material takes the primary colour: the car keeps its colour in every shop",
            "set the paint layer of the body material to primary (matDiffuseColor 2, 1, 1)",
        )
    elif vtype != "VEHICLE_TYPE_TRAILER" and not any("paint" in s["name"] or s["name"].startswith("hash_") for s in m.shaders):
        say("warning", "no paint material", "use vehicle_paint1 or vehicle_paint3 for the body")
    if right := gauges(dials, m, hi):
        shown, drawn = (data.table("dials")["styles"][k]["texture"] for k in (right, dials))
        say(
            "warning",
            f"the needles stand still: the model shows {shown}, but {dials} draws into {drawn}",
            f"<dashboardType>{right}</dashboardType> in vehicles.meta",
        )
    if m.lost_colour:
        say("warning", f"{m.lost_colour} meshes have no vertex colour: black, and they do not dent", "add a white colour layer named Color 1")
    if ytd is not None:
        want = {t for x in (m, hi) if x for s in x.shaders for t in s["textures"].values()}
        reach = {t for p in ("vehshare", *parents) for t in data.table("models")["dictionaries"].get(p, ())}
        gone = sorted(t for t in want if t not in ytd and t not in (hi_ytd or {}) and t not in more_textures and t not in reach)
        if gone:
            homes = Counter(_homes()[t] for t in gone if t in _homes())
            home = homes.most_common(1)[0][0] if homes else ""
            say(
                "warning",
                f"textures in no dictionary this car reads: {', '.join(gone[:8])}" + (f" and {len(gone) - 8} more" if len(gone) > 8 else ""),
                f"the game keeps {homes[home]} of them in {home}: make it the parent in txdRelationships"
                if home and homes[home] * 2 > len(gone) > 1
                else "add them to the .ytd, or fix the names in the materials",
            )
        big = [
            f"{n} {t['width']}x{t['height']}"
            for n, t in ytd.items()
            if t["mips"] > 1 and max(t["width"], t["height"]) > (512 if t["format"].startswith("A8") else 1024)
        ]
        if big:
            say(
                "info",
                f"above the size FiveM Legacy shows for vehicles with default settings (1024, uncompressed 512): {', '.join(big[:6])}",
                "save them smaller: the client drops the top level after downloading it",
            )
        # a chain ends where the short side is 4, so 256x8 is complete with two levels
        flat = [n for n, t in ytd.items() if t["mips"] < min(3, rage.mip_count(t["width"], t["height"])) and max(t["width"], t["height"]) >= 128]
        if flat:
            say("info", f"textures without mip levels: {', '.join(flat[:6])}", "they flicker and are never reduced: build them with mips")
        size = [n for n, t in ytd.items() if any(v & (v - 1) for v in (t["width"], t["height"]))]
        if size:
            say("warning", f"sides are not powers of two: {', '.join(size[:6])}", "use 256, 512, 1024")
        gap = liveries(m, ytd).get("gap")
        if gap:
            say("warning", f"livery {gap}", "rename them")
    return sorted(out, key=lambda p: ("error", "warning", "info").index(p["level"]))


@lru_cache(1)
def _all_bones() -> set[str]:
    return {b for t in data.table("models")["bones"].values() for b in t["bones"]} | {f"wheel_{s}m{n}" for s in "lr" for n in range(1, 4)}


@lru_cache(1)
def _homes() -> dict[str, str]:
    """Texture -> the game dictionary that holds it. vehshare is loaded for every vehicle, the others only for cars that name them as parent."""
    out: dict[str, str] = {}
    for name, found in data.table("models")["dictionaries"].items():
        for t in found:
            out.setdefault(t, name)
    return out


def summary(m: Model, hi: Model | None = None) -> dict:
    """The facts of a model in one screen."""
    has = m.bones.keys()
    size = [round(b - a, 2) for a, b in zip(*m.box)] if m.box else []
    if size and m.wheel:  # it stands on its wheels, and they are not part of the box
        size[2] = round(max(m.box[1][2] - m.bones[m.wheel["bone"]]["pos"][2] + m.wheel["radius"], size[2]), 2)
    shapes = Counter(c["collision"] for c in m.children)
    paints = Counter(PAINT.get(s["paint"], "fixed colour") for s in m.shaders if "paint" in s["name"] or s["paint"])
    out = {
        "size_m": dict(zip(("width", "length", "height"), size)),
        "bones": len(m.bones),
        "doors": sorted(b for b in has if b.startswith("door_") or b in ("bonnet", "boot")),
        "seats": sorted(b for b in has if b.startswith("seat_")),
        "extras": sorted(b for b in has if b.startswith("extra_")),
        "sirens": sum(bool(re.fullmatch(r"siren\d+", b)) for b in has),
        "wheel": m.wheel,
        "windows": {"bones": sum(b.startswith(("window_", "windscreen")) for b in has), "breakable": m.glass},
        "triangles": {**({"hi": hi.lods.get("high", {}).get("triangles", 0)} if hi else {}), **{k: v["triangles"] for k, v in m.lods.items()}},
        "collision": {"parts": len(m.children), "shapes": dict(shapes), "mass": round(m.mass)},
        "materials": dict(Counter(s["name"] for s in m.shaders).most_common(12)),
        "paint": dict(paints),
    }
    return {k: v for k, v in out.items() if v not in (None, [], {}, 0)}

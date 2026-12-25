"""Placements of props, vehicles and removals, read from the formats people have and written back to them.

    scene = read(path, model=None)      # Menyoo, Map Editor, Simple Trainer and Menyoo ini, vMenu, ymap (binary or XML), json, lua, csv, coordinates
    scene.items, scene.removed, scene.skipped
    write(scene, "out.xml", "menyoo")   # menyoo | json | lua | csv

Rotations are world quaternions inside; where a format has angles they are GetEntityRotation(entity, 2) in degrees.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from ..util import ForgeError, read_text, write_text
from . import geo, meta, models

STATIC, FULL_ROTATION = 32, 1
SHADOWS = 1572864


@dataclass
class Item:
    model: str                      # name, or hash_1234ABCD when only the hash is known
    pos: tuple
    rot: tuple = geo.IDENTITY       # world quaternion
    kind: str = "prop"              # prop | vehicle
    lod: float | None = None
    flags: int | None = None        # CEntityDef flags; None = chosen by the builder
    dynamic: bool = False
    tint: int = 0
    scale: tuple = (1.0, 1.0)       # xy, z
    extra: dict = field(default_factory=dict)


@dataclass
class Scene:
    items: list = field(default_factory=list)
    removed: list = field(default_factory=list)   # {"model", "pos", "radius"}
    skipped: Counter = field(default_factory=Counter)
    source: str = ""


def model_name(value) -> str:
    """A model as text: its name where the game's own list knows the hash."""
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str):
        value = value.strip().strip("`'\"")
        if re.fullmatch(r"0x[0-9a-fA-F]{1,8}", value):
            value = int(value, 16)
        elif re.fullmatch(r"-?\d{6,10}", value):
            value = int(value)
        elif meta.is_hash(value):
            value = meta.name_hash(value)
        else:
            return value.lower()
    if isinstance(value, int):
        known = models.props().get(value & 0xFFFFFFFF)
        return known[0] if known else f"hash_{value & 0xFFFFFFFF:08X}"
    return ""


# ---- XML ------------------------------------------------------------------------------------------------------------

def _num(e, tag, default=0.0) -> float:
    try:
        return float((e.findtext(tag) or "").strip().replace(",", ".") or default)
    except ValueError:
        return default


def _menyoo(root) -> Scene:
    s = Scene(source="Menyoo spooner XML")
    for p in root.iter("Placement"):
        kind = (p.findtext("Type") or "3").strip()
        pr = p.find("PositionRotation")
        if pr is None:
            s.skipped["placement without a position"] += 1
            continue
        attached = p.find("Attachment")
        if attached is not None and attached.get("isAttached", "false").lower() == "true":
            s.skipped["attached to another entity (its position is only valid there)"] += 1
            continue
        if kind not in ("2", "3"):
            s.skipped["ped"] += 1
            continue
        lod = _num(p, "LodDistance", 0)
        name = (p.findtext("HashName") or "").strip()
        given = (p.findtext("ModelHash") or "").strip()
        fits = name and meta.name_hash(name.lower()) == meta.name_hash(given.lower() or name.lower())
        model = model_name(name if fits else given or name)
        s.items.append(Item(
            model, tuple(_num(pr, c) for c in "XYZ"), geo.from_euler(_num(pr, "Pitch"), _num(pr, "Roll"), _num(pr, "Yaw")),
            "vehicle" if kind == "2" else "prop", lod=lod if 0 < lod < 10000 else None,
            dynamic=(p.findtext("Dynamic") or "").strip().lower() == "true" and (p.findtext("FrozenPos") or "").strip().lower() != "true",
            tint=max(0, int(_num(p, "ObjectProperties/TextureVariation", 0)))))
    return s


def _map_editor(root) -> Scene:
    s = Scene(source="Map Editor XML")

    def spot(o):
        r, q = o.find("Rotation"), o.find("Quaternion")
        euler = tuple(_num(r, c) for c in "XYZ") if r is not None else (0.0, 0.0, 0.0)
        quat = tuple(_num(q, c) for c in "XYZW") if q is not None else (0.0, 0.0, 0.0, 0.0)
        rot = geo.from_euler(*euler) if any(euler) or not any(quat) else geo.norm(quat)
        return tuple(_num(o.find("Position"), c) for c in "XYZ"), rot
    for o in root.findall("Objects/MapObject"):
        kind = (o.findtext("Type") or "Prop").strip()
        if kind not in ("Prop", "Vehicle"):
            s.skipped[kind.lower()] += 1
            continue
        pos, rot = spot(o)
        s.items.append(Item(model_name(o.findtext("Hash")), pos, rot, "vehicle" if kind == "Vehicle" else "prop",
                            dynamic=(o.findtext("Dynamic") or "").strip().lower() == "true"))
    for o in root.findall("RemoveFromWorld/MapObject"):
        s.removed.append({"model": model_name(o.findtext("Hash")), "pos": spot(o)[0], "radius": 0.5})
    if root.find("Markers") is not None and len(root.find("Markers")):
        s.skipped["marker"] += len(root.find("Markers"))
    return s


def _ymap(m: dict) -> Scene:
    s = Scene(source="ymap")
    for e in m["entities"]:
        if e["_type"] == "CMloInstanceDef":
            s.skipped["interior instance"] += 1
            continue
        if e["lodLevel"] not in ("LODTYPES_DEPTH_HD", "LODTYPES_DEPTH_ORPHANHD"):
            s.skipped["LOD entity"] += 1
            continue
        s.items.append(Item(model_name(e["archetypeName"]), tuple(e["position"]), geo.world(e["rotation"]),
                            lod=e["lodDist"] if e["lodDist"] > 0 else None,
                            flags=e["flags"] & ~8, tint=e["tintValue"], scale=(e["scaleXY"], e["scaleZ"])))
    for c in m["carGenerators"]:
        yaw = math.degrees(math.atan2(-c["orientX"], c["orientY"]))
        s.items.append(Item(model_name(c["carModel"]) if c["carModel"] else "", tuple(c["position"]), geo.from_euler(0, 0, yaw), "vehicle",
                            extra={"generator": {k: v for k, v in c.items() if k not in ("_type", "position", "orientX", "orientY")}}))
    return s


# ---- ini, json, lua, lines --------------------------------------------------------------------------------------------

def _ini(text: str) -> Scene:
    s = Scene(source="trainer ini")
    for block in re.split(r"(?m)^\s*\[", text)[1:]:
        head, _, body = block.partition("]")
        kv = {k.strip().lower(): v.strip() for k, v in re.findall(r"(?m)^\s*([^=;\r\n]+)=([^\r\n]*)", body)}
        if head.strip().lower() == "player" or not {"x", "y", "z"} <= set(kv):
            continue

        def f(k):
            try:
                return float(kv.get(k, "0").replace(",", ".") or 0)
            except ValueError:
                return 0.0
        pos = (f("x"), f("y"), f("z"))
        if "yaw" in kv:  # Menyoo's old format
            if kv.get("type") == "1":
                s.skipped["ped"] += 1
                continue
            s.items.append(Item(model_name("0x" + kv.get("hash", "0").lower().removeprefix("0x")), pos,
                                geo.from_euler(f("pitch"), f("roll"), f("yaw")),
                                "vehicle" if kv.get("type") == "2" else "prop"))
        else:            # Simple Trainer
            q = (f("qx"), f("qy"), f("qz"), f("qw"))
            s.items.append(Item(model_name(kv.get("model", "")), pos, geo.norm(q) if any(q) else geo.from_euler(0, 0, f("h")),
                                dynamic=kv.get("dynamic") == "1"))
    return s


MODEL_KEYS = ("model", "prop", "object", "obj", "modelname", "hashname", "propname", "modelhash", "hash", "name")
POS_KEYS = ("at", "coords", "coord", "position", "pos", "location", "loc")
ROT_KEYS = ("rot", "rotation", "rotate")
YAW_KEYS = ("heading", "h", "yaw", "w")
OBJECT_KEYS = ("model", "at", "heading", "rot", "lod", "tint", "scale", "dynamic", "flags", "type", "kind", "x", "y", "z", "pitch", "roll", "loddist",
               "loddistance",
               "static", "frozen", "freeze", "networked", "id", *MODEL_KEYS[1:], *POS_KEYS[1:], *ROT_KEYS[1:], *YAW_KEYS[1:])


def _triple(v) -> tuple | None:
    """x, y, z and a possible fourth number of any way to write a vector."""
    if isinstance(v, dict):
        low = {str(k).lower(): x for k, x in v.items()}
        if {"x", "y", "z"} <= set(low):
            v = [low["x"], low["y"], low["z"], *([low[k] for k in ("w", "h", "heading") if k in low][:1])]
        elif {"1", "2", "3"} <= set(low):
            v = [low[k] for k in "1234" if k in low]
        else:
            return None
    if isinstance(v, str):
        v = re.findall(r"-?\d+(?:\.\d+)?", v)
    if isinstance(v, (list, tuple)) and 3 <= len(v) <= 4:
        try:
            return tuple(float(x) for x in v)
        except (TypeError, ValueError):
            return None
    return None


def _entry(d: dict, model: str | None) -> Item | None:
    low = {str(k).lower(): v for k, v in d.items()}
    name = next((model_name(low[k]) for k in MODEL_KEYS if k in low and model_name(low[k])), model or "")
    where = next((t for k in POS_KEYS if k in low and (t := _triple(low[k]))), None) or _triple(d)
    if not name or not where:
        return None
    rot = next((t for k in ROT_KEYS if k in low and (t := _triple(low[k]))), None)
    if "pitch" in low or "roll" in low:
        q = geo.from_euler(*(float(low.get(k) or 0) for k in ("pitch", "roll")), float(low.get("yaw") or low.get("heading") or 0))
    elif rot and len(rot) == 4:
        q = geo.norm(rot)
    elif rot:
        q = geo.from_euler(*rot)
    else:
        yaw = next((low[k] for k in (*YAW_KEYS, *ROT_KEYS) if isinstance(low.get(k), (int, float)) and not isinstance(low[k], bool)),
                   where[3] if len(where) == 4 else 0)
        q = geo.from_euler(0, 0, float(yaw))
    lod = low.get("lod", low.get("loddist", low.get("loddistance")))
    scale = low.get("scale", 1)
    scale = tuple(float(x) for x in scale[:2]) if isinstance(scale, (list, tuple)) and len(scale) >= 2 else (float(scale), float(scale))
    frozen = low.get("frozen", low.get("freeze"))
    fixed = SHADOWS | STATIC if low.get("static") or frozen is True else None  # a door leaf that has to stand still needs it said
    return Item(name, where[:3], q, "vehicle" if str(low.get("type", low.get("kind", ""))).lower() in ("vehicle", "car", "2") else "prop",
                lod=float(lod) if lod else None, flags=int(low["flags"]) if "flags" in low else fixed,
                dynamic=bool(low.get("dynamic", frozen is False)), tint=int(low.get("tint", 0) or 0), scale=scale)


def from_list(value, model: str | None = None) -> Scene:
    """Every object with a model and a position anywhere in a json or lua value."""
    s = Scene(source="object list")

    def go(v, inherited):
        if isinstance(v, dict):
            low = {str(k).lower(): x for k, x in v.items()}
            for r in low.get("remove") or [] if isinstance(low.get("remove"), list) else []:
                if isinstance(r, dict) and (e := _entry(r, None)):
                    s.removed.append({"model": e.model, "pos": e.pos, "radius": float(r.get("radius", 0.5))})
            item = _entry(v, inherited)
            if item:
                s.items.append(item)
                return
            own = next((model_name(low[k]) for k in MODEL_KEYS[:-1] if isinstance(low.get(k), (str, int)) and model_name(low[k])), inherited)
            for k, x in v.items():
                if str(k).lower() != "remove":
                    go(x, own)
        elif isinstance(v, (list, tuple)):
            t = _triple(v)
            if t and inherited:
                s.items.append(Item(inherited, t[:3], geo.from_euler(0, 0, t[3] if len(t) == 4 else 0)))
                return
            for x in v:
                go(x, inherited)
    go(value, model_name(model) if model else None)
    return s


def _lua(text: str) -> list:
    """Every table literal of a Lua file as plain values: vectors become lists, hashes numbers, what is computed is left out."""
    from ..luaparse import LuaSyntaxError, callee, constant, parse, walk

    def value(n):
        if n.k == "Table":
            arr, obj = [], {}
            for key, v in n.items:
                got = value(v)
                if key is None:
                    arr.append(got)
                    continue
                try:
                    obj[constant(key)] = got
                except ValueError:
                    pass
            return {**{i + 1: v for i, v in enumerate(arr)}, **obj} if obj else arr
        if n.k == "Paren":
            return value(n.e)
        if n.k == "Hash":
            return n.value
        if n.k == "Call":
            name = (callee(n) or "").lower()
            if name in ("vector3", "vector4", "vec3", "vec4", "vec", "vector2", "vec2"):
                out = []
                for a in n.args:
                    v = value(a)
                    out += v if isinstance(v, list) else [v]
                return out if all(isinstance(x, (int, float)) for x in out) else None
            if name in ("joaat", "gethashkey") and len(n.args) == 1 and n.args[0].k == "Str":
                return n.args[0].value
            return None
        try:
            return constant(n)
        except ValueError:
            return None
    try:
        tree = parse(text)
    except LuaSyntaxError as e:
        raise ForgeError(f"the Lua file does not parse: {e}", "fix it, or pass only the table") from e
    out, inside = [], set()
    for n in walk(tree):
        if n.k == "Table" and id(n) not in inside:
            inside.update(id(x) for x in walk(n))
            out.append(value(n))
        elif n.k == "Call" and id(n) not in inside and (callee(n) or "").lower() in ("vector3", "vector4", "vec3", "vec4"):
            inside.update(id(x) for x in walk(n))
            out.append([value(n)])
    return out


def _lines(text: str, model: str | None) -> Scene:
    """`x, y, z, heading` per line, with or without vector3(...), or rows with a model name; also csv with a header."""
    rows = [r for r in text.splitlines() if r.strip() and not r.lstrip().startswith(("#", "//", "--"))]
    first = [c.strip().lower() for c in re.split(r"[,;\t]", rows[0])] if rows else []
    if {"x", "y", "z"} <= set(first):
        sep = next(c for c in ",;\t" if c in rows[0])
        return from_list(list(csv.DictReader(io.StringIO("\n".join([",".join(first).replace(",", sep), *rows[1:]])), delimiter=sep)), model)
    s = Scene(source="coordinate list")
    for r in rows:
        name = re.search(r"\b(?!vector\d|vec\d|vec\b)[A-Za-z][A-Za-z0-9_]*[_][A-Za-z0-9_]+\b|\bhash_[0-9A-Fa-f]{8}\b", r)
        n = [float(x) for x in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.]*[A-Za-z_])",
                                          re.sub(r"\bvec(?:tor)?\d?\b", " ", r.replace(name[0], " ") if name else r))]
        m = model_name(name[0]) if name else model_name(model) if model else ""
        if len(n) not in (3, 4, 6) or not m:
            s.skipped["line without a model" if len(n) in (3, 4, 6) else "line that is no coordinate"] += 1
            continue
        s.items.append(Item(m, tuple(n[:3]), geo.from_euler(*n[3:]) if len(n) == 6 else geo.from_euler(0, 0, n[3] if len(n) == 4 else 0)))
    return s


def read(path, model: str | None = None) -> Scene:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no file {path}", "check the path")
    data = path.read_bytes()
    ext = path.suffix.lower()
    if data[:4] == b"RSC7" or ext == ".ymap":
        m = meta.load(path)
        if m["_type"] != "CMapData":
            raise ForgeError(f"{path.name} is a ytyp: it defines models and places nothing", "give the ymap")
        return _ymap(m)
    text = read_text(path)
    s = None
    if text.lstrip("\ufeff \r\n\t").startswith("<"):
        try:
            root = ET.fromstring(re.sub(r"<\?xml[^>]*\?>", "", text.lstrip("\ufeff"), count=1).strip())
        except ET.ParseError as e:
            raise ForgeError(f"{path.name} does not parse: {e}", "export it again") from e
        if root.tag == "CMapData":
            s = _ymap(meta.from_xml(text))
        elif root.tag == "Map":
            s = _map_editor(root)
        elif root.find(".//Placement") is not None or root.tag == "SpoonerPlacements":
            s = _menyoo(root)
        else:
            raise ForgeError(f"{path.name}: <{root.tag}> is not a map format known here",
                             "known: Menyoo <SpoonerPlacements>, Map Editor <Map>, ymap <CMapData>")
    elif ext == ".json" or text.lstrip()[:1] in "[{" and ext not in (".lua", ".ini"):
        try:
            value = json.loads(text)
        except ValueError as e:
            if ext == ".json":
                raise ForgeError(f"{path.name} is not valid JSON: {e}", "fix the JSON") from e
            value = _lua("return " + text)
        s = from_list(value, model)
    elif ext == ".lua":
        s = from_list(_lua(text), model)
    elif re.search(r"(?m)^\s*\[[^\]]+\]\s*$", text) and re.search(r"(?mi)^\s*x\s*=", text):
        s = _ini(text)
    else:
        s = _lines(text, model)
    if not s.items and not s.removed:
        why = "; ".join(f"{n} x {k}" for k, n in s.skipped.items())
        raise ForgeError(f"{path.name}: no placed object found" + (f" ({why})" if why else ""),
                         "every object needs a model and a position; a bare coordinate list needs --model <name>")
    return s


# ---- writing ----------------------------------------------------------------------------------------------------------

def _f(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".") if v else "0"


def rows(scene: Scene) -> list[dict]:
    out = []
    for i in scene.items:
        p, r, y = (round(a, 3) + 0.0 for a in geo.to_euler(i.rot))
        row = {"model": i.model, "at": [round(c, 4) for c in i.pos], **({"rot": [p, r, y]} if p or r else {"heading": round(y % 360, 3)})}
        row |= {k: v for k, v in (("lod", i.lod), ("flags", i.flags), ("tint", i.tint)) if v}
        if i.kind != "prop":
            row["type"] = i.kind
        if i.dynamic:
            row["dynamic"] = True
        if i.scale != (1.0, 1.0):
            row["scale"] = list(i.scale)
        out.append(row)
    return out


def write(scene: Scene, path, kind: str) -> str:
    data = rows(scene)
    if kind == "json":
        objects = ",\n    ".join(json.dumps(r) for r in data)
        text = "{\n  \"objects\": [\n    " + objects + "\n  ]" + (",\n  \"remove\": " + json.dumps(
            [{"model": r["model"], "at": list(r["pos"]), "radius": r["radius"]} for r in scene.removed]) if scene.removed else "") + "\n}\n"
    elif kind == "lua":
        text = "return {\n" + "".join(
            f"    {{ model = `{r['model']}`, coords = vec3({', '.join(_f(c) for c in r['at'])}), rotation = "
            f"vec3({', '.join(_f(c) for c in r.get('rot', [0, 0, r.get('heading', 0)]))}) }},\n"
            if not r["model"].startswith("hash_") else
            f"    {{ model = 0x{r['model'][5:]}, coords = vec3({', '.join(_f(c) for c in r['at'])}), rotation = "
            f"vec3({', '.join(_f(c) for c in r.get('rot', [0, 0, r.get('heading', 0)]))}) }},\n"
            for r in data) + "}\n"
    elif kind == "csv":
        text = "model,x,y,z,pitch,roll,yaw\n" + "".join(",".join([r["model"], *map(_f, r["at"]),
                                                                  *map(_f, r.get("rot", [0, 0, r.get("heading", 0)]))]) + "\n" for r in data)
    elif kind == "menyoo":
        out = ['<?xml version="1.0" encoding="ISO-8859-1"?>\n<SpoonerPlacements>\n\t<Note />\n']
        for n, (i, r) in enumerate(zip(scene.items, data), 1):
            rot = r.get("rot", [0, 0, r.get("heading", 0)])
            frozen = str(not i.dynamic).lower()
            fields = {"ModelHash": f"0x{meta.name_hash(i.model):08x}", "Type": 2 if i.kind == "vehicle" else 3, "Dynamic": str(i.dynamic).lower(),
                      "FrozenPos": frozen, "HashName": "" if meta.is_hash(i.model) else escape(i.model), "InitialHandle": n, "OpacityLevel": 255,
                      "LodDistance": int(i.lod or 16960), "IsVisible": "true"}
            out.append("\t<Placement>\n" + "".join(f"\t\t<{t}>{v}</{t}>\n" for t, v in fields.items()) + "\t\t<PositionRotation>\n"
                       + "".join(f"\t\t\t<{t}>{_f(v)}</{t}>\n" for t, v in zip(("X", "Y", "Z", "Pitch", "Roll", "Yaw"), (*r["at"], *rot)))
                       + '\t\t</PositionRotation>\n\t\t<Attachment isAttached="false" />\n\t</Placement>\n')
        text = "".join(out) + "</SpoonerPlacements>\n"
    else:
        raise ForgeError(f"no export format {kind}", "use json, lua, csv or menyoo")
    write_text(Path(path), text)
    return str(path)

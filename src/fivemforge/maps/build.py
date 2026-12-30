"""map build: placements to a finished resource: ymaps, a ytyp for own models and lights, _manifest.ymf, scripts, fxmanifest.

The spec is json. Every field is optional except that something has to be placed or removed:

    {"name": "abc_market", "lod": 120,
     "import": ["market.xml"], "move": {"from": [0,0,0], "to": [100,0,0], "turn": 90},
     "objects": [{"model": "prop_table_03", "at": [1, 2, 3], "heading": 90}, {"model": "...", "at": [..], "rot": [pitch, roll, yaw]}],
     "models": {"abc_stall": {"file": "stall.glb", "collision": "mesh"}},
     "cars": [{"model": "police", "at": [..], "heading": 0}],
     "lights": [{"at": [..], "colour": "#ffd9a0", "reach": 8, "hours": [20, 6]}],
     "timecycle": [{"name": "int_extlight_small", "from": [..], "to": [..]}],
     "remove": [{"model": "prop_bin_01a", "at": [..], "radius": 0.5}], "vanilla": "auto"}
"""
from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path

from ..util import ForgeError, joaat
from . import drawable, geo, merge, meta, models, places, shell, surfaces
from .package import Out, clean_name, only, read_spec

FIELDS = ("name", "lod", "import", "move", "objects", "models", "cars", "lights", "timecycle", "remove", "vanilla")
CHUNK, SPAN = 512, 300.0   # entities and metres of one ymap, as the usual tools split
GENERATOR = 3680           # day, night, single player, network, low priority: what most of the game's parking spots carry
POLICE = {4: "police", 8: "fire", 16: "ambulance"}
AMBIENT, DYNAMIC, STATIC = 536870912, 131072, 32


# ---- archetypes ----------------------------------------------------------------------------------------------------------

def archetype(name: str, lo, hi, lod: float, *, flags: int = STATIC, textures: str = "", physics: str = "", special: int = 0,
              kind: str = "CBaseArchetypeDef",
              **more) -> dict:
    mid, radius = drawable.sphere_of(lo, hi)
    return meta.new(kind, name=name, assetName=name, assetType="ASSET_TYPE_DRAWABLE", bbMin=tuple(lo), bbMax=tuple(hi), bsCentre=mid, bsRadius=radius,
                    lodDist=float(lod), hdTextureDist=max(5.0, round(lod / 2)), flags=flags, textureDictionary=textures, physicsDictionary=physics,
                    specialAttribute=special, **more)


def hours_mask(hours) -> int:
    """[20, 6] = from 20:00 to 06:00."""
    if not (isinstance(hours, list) and len(hours) == 2 and all(isinstance(h, int) and 0 <= h <= 24 for h in hours)):
        raise ForgeError(f"hours: {hours!r} is not a time span", "write [20, 6] for 20:00 to 06:00")
    a, b = hours[0] % 24, hours[1] % 24
    span = [(a + i) % 24 for i in range((b - a) % 24 or 24)]
    return sum(1 << h for h in span)


def point(value, where: str) -> tuple:
    if not (isinstance(value, (list, tuple)) and len(value) >= 3 and all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in value[:3])):
        raise ForgeError(f"{where}: {value!r} is not a position", "write [x, y, z]")
    if max(abs(c) for c in value[:3]) > 16000:
        raise ForgeError(f"{where}: {value!r} is outside the world", "coordinates are metres; the playable map ends near 8000")
    return tuple(float(c) for c in value[:3])


# ---- lights --------------------------------------------------------------------------------------------------------------

LIGHT_FIELDS = ("at", "colour", "color", "intensity", "reach", "kind", "direction", "cone", "shadows", "hours", "fixture", "flashiness")


# fixture: (size of what glows, what shines, metres it hangs down)
FIXTURES = {"none": ((0.004, 0.004, 0.004), "Spot", 0), "bulb": ((0.09, 0.09, 0.09), "Point", 0), "panel": ((0.6, 0.6, 0.03), "Spot", 0),
            "tube": ((1.2, 0.07, 0.05), "Spot", 0.06), "downlight": ((0.13, 0.13, 0.012), "Spot", 0), "pendant": ((0.1, 0.1, 0.12), "Spot", 0.75)}


def _fixture(mesh, kind: str, txd: str):
    """What holds the glowing part. The glow itself hangs around the origin."""
    dark, steel = surfaces.surface("paint #1d1f21", txd), surfaces.surface("metal", txd)
    if kind == "tube":
        shell.block(mesh, (-0.65, -0.07, 0.025), (0.65, 0.07, 0.085), surfaces.surface("paint", txd), lambda *_: drawable.WHITE)
        for x in (-0.625, 0.6):
            shell.block(mesh, (x, -0.04, -0.03), (x + 0.025, 0.04, 0.025), steel, lambda *_: drawable.WHITE)
    elif kind == "downlight":
        for lo, hi in (((-0.09, -0.09), (0.09, -0.065)), ((-0.09, 0.065), (0.09, 0.09)), ((-0.09, -0.065), (-0.065, 0.065)), ((0.065, -0.065), (0.09, 0.065))):
            shell.block(mesh, (*lo, -0.014), (*hi, 0.006), steel, lambda *_: drawable.WHITE)
    elif kind == "pendant":
        shell.block(mesh, (-0.006, -0.006, 0.2), (0.006, 0.006, 0.77), dark, lambda *_: drawable.WHITE)
        shell.block(mesh, (-0.05, -0.05, 0.75), (0.05, 0.05, 0.77), dark, lambda *_: drawable.WHITE)
        ring = [(math.cos(math.radians(30 * i)), math.sin(math.radians(30 * i))) for i in range(13)]
        for (ax, ay), (bx, by) in zip(ring, ring[1:]):   # a shade like a bell, seen from outside and from below
            for low, high, r0, r1 in ((-0.02, 0.10, 0.19, 0.16), (0.10, 0.20, 0.16, 0.03)):
                pts = [(ax * r0, ay * r0, low), (bx * r0, by * r0, low), (bx * r1, by * r1, high), (ax * r1, ay * r1, high)]
                out = geo.unit(geo.normal(pts))
                shell.face(mesh, pts, dark, out, lambda *_: drawable.WHITE)
                shell.face(mesh, [geo.scale(p, 0.985) for p in pts], steel, geo.scale(out, -1), lambda *_: drawable.WHITE)


def light_model(name: str, d: dict, txd: str) -> tuple[drawable.Drawable, set]:
    """A lamp as a model of its own: the game has no free-standing lights in a ymap, a light always belongs to a drawable."""
    only(d, LIGHT_FIELDS, "light")
    colour = d.get("colour") or d.get("color") or "#ffd6aa"
    look = surfaces.surface(f"light {colour}", txd)
    fixture = d.get("fixture", "none")
    if fixture not in FIXTURES:
        raise ForgeError(f"light: no fixture {fixture!r}", "none (only the light), " + ", ".join(k for k in FIXTURES if k != "none"))
    size, shines, _ = FIXTURES[fixture]
    kind = {"point": "Point", "spot": "Spot", "capsule": "Capsule"}.get(str(d.get("kind", shines)).lower())
    if not kind:
        raise ForgeError(f"light: no kind {d['kind']!r}", "point or spot")
    out = drawable.Drawable(name)
    shell.block(out.mesh(), geo.scale(size, -0.5), geo.scale(size, 0.5), look, lambda *_: drawable.WHITE)
    _fixture(out.mesh(), fixture, txd)
    out.lights = [drawable.Light(
        (0.0, 0.0, -size[2] / 2 - 0.02), tuple(  # below the lamp: inside its own model it would light little else
            round(c * 255) for c in surfaces._hex(colour)),
        float(d.get("intensity", 12)),
        float(d.get("reach", 8)), kind, tuple(d.get("direction", (0, 0, -1))), tuple(d.get("cone", (30, 80))), bool(d.get("shadows", False)),
        hours_mask(d["hours"]) if d.get("hours") else 0xFFFFFF, int(d.get("flashiness", 0)))]
    return out, out.mesh().looks


# ---- entities ------------------------------------------------------------------------------------------------------------

def dims(model: str, own: dict) -> dict | None:
    """Box and LOD distance of a model: this resource's archetypes first, then the game's."""
    return own.get(meta.name_hash(model)) or models.find(model)


def entity(item: places.Item, default_lod: float | None, own: dict) -> dict:
    d = dims(item.model, own)
    door = bool(d and d["kind"] == "door")
    flags = item.flags
    if flags is None:
        flags = places.SHADOWS | (0 if item.dynamic or door else places.STATIC)
    pitch, roll, _ = geo.to_euler(item.rot)
    if abs(pitch) > 0.01 or abs(roll) > 0.01:
        flags |= places.FULL_ROTATION
    lod = item.lod or default_lod or (d["lod"] if d and d["lod"] > 0 else 100.0)
    return meta.new("CEntityDef", archetypeName=item.model, flags=flags, position=item.pos, rotation=geo.stored(item.rot), lodDist=float(lod),
                    tintValue=item.tint,
                    scaleXY=float(item.scale[0]), scaleZ=float(item.scale[1]),
                    guid=joaat(f"{item.model}{item.pos[0]:.3f}{item.pos[1]:.3f}{item.pos[2]:.3f}"))


def entity_box(e: dict, own: dict) -> tuple:
    d = dims(e["archetypeName"], own)
    if not d or e["_type"] == "CMloInstanceDef":
        return geo.grow(e["position"], e["position"], 5.0)
    return geo.world_box(d["lo"], d["hi"], e["position"], geo.world(e["rotation"]), e["scaleXY"], e["scaleZ"])


def extents(m: dict, own: dict):
    """Fill in both boxes: what the entities cover, and how far away the map has to be loaded."""
    solid, stream = [], []
    for e in m["entities"]:
        b = entity_box(e, own)
        d = dims(e["archetypeName"], own)
        lod = e["lodDist"] if e["lodDist"] > 0 else (d or {}).get("lod") or 100.0
        solid += b
        stream += geo.grow(*b, lod)
    for c in m["carGenerators"]:
        solid += geo.grow(c["position"], c["position"], 3.0)
        stream += geo.grow(c["position"], c["position"], 200.0)
    for t in m["timeCycleModifiers"]:
        solid += (t["minExtents"], t["maxExtents"])
        stream += geo.grow(t["minExtents"], t["maxExtents"], 100.0)
    if solid:
        m["entitiesExtentsMin"], m["entitiesExtentsMax"] = geo.bounds(solid)
        m["streamingExtentsMin"], m["streamingExtentsMax"] = geo.bounds(stream)


def content_flags(m: dict) -> int:
    levels = {e["lodLevel"] for e in m["entities"]}
    v = 1 if levels & {"LODTYPES_DEPTH_HD", "LODTYPES_DEPTH_ORPHANHD"} else 0
    v |= 2 if levels & {"LODTYPES_DEPTH_LOD", "LODTYPES_DEPTH_SLOD1"} else 0
    v |= 4 if levels & {"LODTYPES_DEPTH_SLOD2", "LODTYPES_DEPTH_SLOD3", "LODTYPES_DEPTH_SLOD4"} else 0
    v |= 8 if any(e["_type"] == "CMloInstanceDef" for e in m["entities"]) else 0
    v |= 32 if m["boxOccluders"] or m["occludeModels"] else 0
    return v | (64 if m["physicsDictionaries"] else 0)


def split(entities: list) -> list[list]:
    """Halve along the longer side until a chunk is small enough to load and unload on its own."""
    def go(part):
        lo, hi = geo.bounds(e["position"] for e in part)
        span = [hi[i] - lo[i] for i in range(2)]
        if len(part) <= CHUNK and max(span) <= SPAN or max(span) < 1.0:
            return [part]
        axis = span.index(max(span))
        part = sorted(part, key=lambda e: e["position"][axis])
        if len(part) <= CHUNK:  # sparse: cut at the widest gap
            cut = max(range(1, len(part)), key=lambda i: part[i]["position"][axis] - part[i - 1]["position"][axis])
        else:
            cut = len(part) // 2
        return go(part[:cut]) + go(part[cut:])
    return go(entities) if entities else []


# ---- removing what the game placed -----------------------------------------------------------------------------------------

HIDE = """-- Generated by fivemforge map build. Props of the base map this resource takes away; a hide is local to each client.
-- Large ones keep their far model, which belongs to another map file: look from a distance. fivemforge guide maps
local hidden = {
%s}

for i = 1, #hidden do
    local prop = hidden[i]
    CreateModelHide(prop.coords.x, prop.coords.y, prop.coords.z, prop.radius, prop.model, true)
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end

    for i = 1, #hidden do
        local prop = hidden[i]
        RemoveModelHide(prop.coords.x, prop.coords.y, prop.coords.z, prop.radius, prop.model, false)
    end
end)
"""


def lua_model(name: str) -> str:
    return f"0x{name[5:].upper()}" if meta.is_hash(name) else f"`{name}`"


def hide_script(removed: list) -> str:
    rows = [f"    {{ model = {lua_model(r['model'])}, coords = vec3({r['pos'][0]:.3f}, {r['pos'][1]:.3f}, {r['pos'][2]:.3f}), radius = "
            f"{r['radius']:.2f} }},\n" for r in removed]
    return HIDE % "".join(rows)


def holding(removed: list) -> dict[str, Path]:
    """{ymap: file} of the maps of the installed game that place what is to be removed."""
    from .. import place, vanilla
    if not vanilla.ready():
        raise ForgeError('"vanilla": "auto" needs the index of your game', "about a minute, it only reads the game; or name the ymap files yourself",
                         next="fivemforge vanilla index")
    out: dict = {}
    for r in removed:
        out |= place.holders(r["model"], r["pos"], r["radius"])
    return out


def edit_vanilla(path: Path, removed: list, name: str = "") -> tuple[str, str, list, list]:
    """(ymap name, XML, removed entries that were found, notes) of a game ymap without some of its entities."""
    m = merge.read(path)
    name = name or path.name.split(".")[0].lower()
    found, notes, gone = [], [], set()
    for r in removed:
        near = [(math.dist(e["position"], r["pos"]), i) for i, e in enumerate(m["entities"])
                if meta.name_hash(e["archetypeName"]) == meta.name_hash(r["model"]) and math.dist(e["position"], r["pos"]) <= max(r["radius"], 0.05)]
        if near:
            found.append(r)
            gone |= {i for _, i in near}
    for i in gone:
        e = m["entities"][i]
        if e["parentIndex"] >= 0 and e["flags"] & 8:
            notes.append(f"{(models.find(e['archetypeName']) or {'name': e['archetypeName']})['name']} in {name} has a far model in the parent map {m['parent']}: it stays visible from a distance until "
                         f"that map is edited too")
    merge.drop(m, gone)
    return name, meta.to_xml(m), found, notes


# ---- the build -------------------------------------------------------------------------------------------------------------

def load_spec(path) -> tuple[dict, Path]:
    """A spec, or any file with placements, which then is the whole map."""
    path = Path(path)
    if path.suffix.lower() == ".json" and path.is_file():
        try:
            value = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError:
            return read_spec(path)  # reports the line
        if isinstance(value, dict) and "rooms" in value:
            raise ForgeError("this describes the rooms of an interior", "fivemforge map mlo builds interiors",
                             next=f"fivemforge map mlo {path} --out <resource>")
        if isinstance(value, dict) and (set(value) & set(FIELDS) - {"name"} or isinstance(value.get("name"), str)
                                        and not any(isinstance(v, (list, dict)) and v for v in value.values())):
            return value, path.resolve().parent
    if not path.is_file():
        return read_spec(path)
    return {"name": path.stem, "import": [str(path.resolve())]}, path.resolve().parent


def gather(spec: dict, base: Path, model: str | None = None) -> places.Scene:
    scene = places.Scene(source="spec")
    for name in [spec["import"]] if isinstance(spec.get("import"), str) else spec.get("import") or []:
        part = places.read(Path(name) if Path(name).is_absolute() else base / name, model)
        scene.items += part.items
        scene.removed += part.removed
        scene.skipped += part.skipped
        scene.source = part.source
    if spec.get("move"):
        only(spec["move"], ("from", "to", "turn"), "move")
        a, b = point(spec["move"].get("from", [0, 0, 0]), "move.from"), point(spec["move"].get("to", spec["move"].get("from", [0, 0, 0])), "move.to")
        q = geo.from_euler(0, 0, float(spec["move"].get("turn", 0)))
        for i in scene.items:
            i.pos, i.rot = geo.add(b, geo.rotate(q, geo.sub(i.pos, a))), geo.mul(q, i.rot)
        for r in scene.removed:
            r["pos"] = geo.add(b, geo.rotate(q, geo.sub(r["pos"], a)))
    for n, o in enumerate(spec.get("objects") or []):
        if not isinstance(o, dict):
            raise ForgeError(f"objects[{n}] is no object", 'write {"model": "prop_bench_01a", "at": [x, y, z], "heading": 0}')
        only({k.lower(): v for k, v in o.items()}, places.OBJECT_KEYS, f"objects[{n}]")
        item = places._entry(o, None)
        if not item:
            raise ForgeError(f"objects[{n}] needs a model and a position", 'write {"model": "prop_bench_01a", "at": [x, y, z], "heading": 0}')
        point(item.pos, f"objects[{n}].at")
        scene.items.append(item)
    for n, r in enumerate(spec.get("remove") or []):
        only(r, ("model", "at", "radius"), f"remove[{n}]")
        if not r.get("model"):
            raise ForgeError(f"remove[{n}] has no model",
                             "the game hides props by model and position; read them with a prop finder in the game or from the ymap")
        scene.removed.append({"model": places.model_name(r["model"]), "pos": point(r.get("at"), f"remove[{n}].at"),
                              "radius": float(r.get("radius", 0.5))})
    return scene


def generator(item: places.Item | None, spec: dict | None, where: str) -> dict:
    """A parking spot: the game puts a car there when a player comes near and traffic is on."""
    if spec is not None:
        only(spec, ("model", "at", "heading", "group", "flags", "colours", "livery", "service"), where)
        pos, yaw = point(spec.get("at"), where + ".at"), float(spec.get("heading", 0))
        flags = int(spec.get("flags", GENERATOR))
        if spec.get("service"):
            bit = next((b for b, n in POLICE.items() if n == spec["service"]), None)
            if bit is None:
                raise ForgeError(f"{where}: no service {spec['service']!r}", "police, fire or ambulance")
            flags |= bit
        colours = [*(spec.get("colours") or []), -1, -1, -1, -1][:4]
        more = {"carModel": places.model_name(spec.get("model", "")), "popGroup": spec.get("group", ""), "livery": int(spec.get("livery", -1)),
                "flags": flags,
                **{f"bodyColorRemap{i + 1}": c for i, c in enumerate(colours)}}
    else:
        pos, yaw = item.pos, geo.heading(item.rot)
        more = item.extra.get("generator") or {"carModel": item.model, "flags": GENERATOR}
    a = math.radians(yaw)
    return meta.new("CCarGen", position=pos, orientX=-math.sin(a) * 5 + 0.0, orientY=math.cos(a) * 5, **more)


def build(source, out, *, name: str | None = None, model: str | None = None, edition: str = "both", keep_xml=None, force: bool = False) -> dict:
    spec, base = load_spec(source)
    only(spec, FIELDS, "spec")
    name = clean_name(name or spec.get("name") or Path(out).name)
    scene = gather(spec, base, model)
    pack = Out(out, name, edition, keep_xml, force)
    own = resource_dims(pack.root)
    notes, archetypes, looks = [], [], {}
    with tempfile.TemporaryDirectory(prefix="forge-map-") as td:
        tmp = Path(td)
        converted = _custom_models(spec, base, pack, archetypes, own, notes, tmp)
        items = [i for i in scene.items if i.kind == "prop"]
        items += _lamps(spec, name, pack, archetypes, own, looks)
        entities = [entity(i, spec.get("lod"), own) for i in items]
        cars = [generator(i, None, "") for i in scene.items if i.kind == "vehicle"] + [generator(None, c, f"cars[{n}]")
                                                                                       for n, c in enumerate(spec.get("cars") or [])]
        zones = [_zone(t, n) for n, t in enumerate(spec.get("timecycle") or [])]
        if not (entities or cars or zones or scene.removed):
            raise ForgeError("nothing to place", 'the spec needs "objects", "import", "cars", "lights", "timecycle" or "remove"')
        unknown = sorted({e["archetypeName"] for e in entities if not dims(e["archetypeName"], own) and not models.known(e["archetypeName"])})
        chunks = split(entities) or ([[]] if cars or zones else [])
        maps = []
        for n, part in enumerate(chunks):
            m = meta.new("CMapData", name=name if len(chunks) == 1 else f"{name}_{n}", entities=part)
            maps.append(m)
        for c in cars:
            _nearest(maps, c["position"])["carGenerators"].append(c)
        for z in zones:
            _nearest(maps, geo.scale(geo.add(z["minExtents"], z["maxExtents"]), 0.5))["timeCycleModifiers"].append(z)
        for m in maps:
            m["contentFlags"] = content_flags(m)
            extents(m, own)
            pack.add(f"{m['name']}.ymap", meta.to_xml(m))
            pack.imaps[m["name"]] = [name] if archetypes else []
        if archetypes:
            pack.ityps.append(name)
            pack.add(f"{name}.ytyp", meta.to_xml(meta.new("CMapTypes", name=name, archetypes=archetypes)))
        if looks:
            folder = tmp / f"{name}_txd"
            pack.add(f"{name}_txd.ytd", drawable.dictionary_xml(surfaces.encode(looks.values(), folder)), tmp)
        hidden = list(scene.removed)
        given = spec.get("vanilla") or []
        if given in ("auto", ["auto"]):
            sources = holding(scene.removed)
        else:
            sources = {Path(v).name.split(".")[0].lower(): Path(v) if Path(v).is_absolute() else base / v for v in ([given] if isinstance(given, str) else given)}
        for vname, path in sources.items():
            if not path.is_file():
                raise ForgeError(f"no file {path}", 'write "vanilla": "auto": the forge finds the ymap in your installed game and takes it out')
            vname, xml, found, more = edit_vanilla(path, scene.removed, vname)
            notes += more
            if not found:
                notes.append(f"{vname}: none of the props to remove is in this ymap, it was left out")
                continue
            hidden = [r for r in hidden if r not in found]
            pack.add(f"{vname}.ymap", xml)
        if hidden:
            pack.scripts["client/hide.lua"] = hide_script(hidden)
            pack.client.append("client/hide.lua")
            if any((d := models.find(r["model"])) and d["lod"] >= 150 for r in hidden):
                notes.append("a hidden prop of the game that is seen from afar keeps its far model: look from a distance, and take it out of the "
                             "ymap when it shows: \"vanilla\": \"auto\" in the spec")
            for r in hidden:
                if any(meta.name_hash(i.model) == meta.name_hash(r["model"]) and math.dist(i.pos, r["pos"]) <= r["radius"] for i in items):
                    notes.append(f"{r['model']} is hidden and placed within {r['radius']} m of the same point: the new one disappears as well; edit "
                                 f"the vanilla ymap instead")
        done = pack.write()
    result = {**done, "map": name, "source": scene.source, "entities": len(entities),
              "ymaps": [{"name": m["name"], "entities": len(m["entities"]), "cars": len(m["carGenerators"]), "centre": _round(geo.scale(geo.add(
                  m["entitiesExtentsMin"], m["entitiesExtentsMax"]), 0.5)),
                  "loads_within": round(max(b - a for a, b in zip(m["streamingExtentsMin"], m["streamingExtentsMax"])) / 2)}
                  for m in maps][:12]}
    if converted:
        result["models"] = dict(list(converted.items())[:12])
    if len(maps) > 12:
        result["more_ymaps"] = len(maps) - 12
    if scene.removed:
        result["removed"] = {"by_script": len(hidden), "in_ymap": len(scene.removed) - len(hidden)}
    if scene.skipped:
        result["skipped"] = dict(scene.skipped)
    if unknown:
        result["unknown_models"] = [{"model": u, **({"close": near} if (near := [] if meta.is_hash(u) else models.near(u, 3)) else {})}
                                    for u in unknown[:10]]
        notes.append(f"{len(unknown)} models are neither in this resource nor in the game (build {models.BUILD}): they stay invisible unless another "
                     f"resource streams them")
    if notes:
        result["notes"] = list(dict.fromkeys(notes))
    return result


def _round(p):
    return [round(c, 2) for c in p]


def _nearest(maps: list, p) -> dict:
    return min(maps, key=lambda m: min((math.dist(e["position"], p) for e in m["entities"]), default=0.0))


def _zone(t: dict, n: int) -> dict:
    only(t, ("name", "from", "to", "strength", "range", "hours"), f"timecycle[{n}]")
    if not t.get("name"):
        raise ForgeError(f"timecycle[{n}] has no name", "the name of a timecycle modifier: fivemforge data timecycles <words>")
    a, b = point(t.get("from"), f"timecycle[{n}].from"), point(t.get("to"), f"timecycle[{n}].to")
    lo, hi = geo.bounds((a, b))
    h = t.get("hours") or [0, 23]  # 0 to 23 is how the game writes "always"
    return meta.new("CTimeCycleModifier", name=str(t.get("name") or ""), minExtents=lo, maxExtents=hi, percentage=float(t.get("strength", 100)),
                    range=float(t.get("range", 5)), startHour=h[0] % 24, endHour=h[1] % 24)


def _lamps(spec: dict, name: str, pack: Out, archetypes: list, own: dict, looks: dict) -> list:
    """One model per kind of lamp, one entity per lamp."""
    kinds, items = {}, []
    for n, d in enumerate(spec.get("lights") or []):
        where = point(d.get("at"), f"lights[{n}].at")
        key = json.dumps({k: v for k, v in d.items() if k != "at"}, sort_keys=True)
        if key not in kinds:
            lamp = f"{name}_lamp_{len(kinds)}"
            model, seen = light_model(lamp, d, name)
            lo, hi, _, _ = model.box()
            lod = max(60.0, float(d.get("reach", 8)) * 8)
            archetypes.append(archetype(lamp, lo, hi, lod, flags=8192 | STATIC, textures=f"{name}_txd"))
            own[joaat(lamp)] = {"name": lamp, "lo": lo, "hi": hi, "lod": lod, "kind": "prop"}
            pack.add(f"{lamp}.ydr", model.to_xml())
            looks.update({s.key: s for s in seen})
            kinds[key] = lamp
        items.append(places.Item(kinds[key], where))
    return items


def _custom_models(spec, base, pack, archetypes, own, notes, tmp) -> dict:
    """Converts the `models` of a spec; {model: size, shader of each material}."""
    out = {}
    for model, d in (spec.get("models") or {}).items():
        from . import props  # starts Blender, so only when there is a model to convert
        d = {"file": d} if isinstance(d, str) else dict(d)
        file = d.pop("file", None)
        if not file:
            raise ForgeError(f"models.{model} has no file", 'write {"file": "stall.glb"}')
        path = Path(file) if Path(file).is_absolute() else base / file
        made = props.convert(path, clean_name(model), tmp / "props", **props.options(d, f"models.{model}"))
        archetypes.append(made["archetype"])
        a = made["archetype"]
        own[joaat(a["name"])] = {"name": a["name"], "lo": a["bbMin"], "hi": a["bbMax"], "lod": a["lodDist"], "kind": "prop"}
        pack.add(f"{a['name']}.ydr", made["xml"], made["textures"])
        notes += [f"{model}: {x}" for x in made["notes"]]
        out[a["name"]] = {k: made["report"][k] for k in ("size", "materials")}
    return out


def resource_dims(root: Path) -> dict:
    """Archetypes of the ytyps that already lie in a resource, by hash."""
    out = {}
    for f in sorted(Path(root).glob("stream/**/*.ytyp")) if Path(root).is_dir() else []:
        try:
            m = meta.load(f)
        except ForgeError:
            continue
        for a in m["archetypes"]:
            moves = a["flags"] & DYNAMIC and not a["flags"] & STATIC
            kind = "interior" if a["_type"] == "CMloArchetypeDef" else "door" if a["flags"] & 1 << 26 else "movable" if moves else "prop"
            out[meta.name_hash(a["name"])] = {"name": a["name"], "lo": a["bbMin"], "hi": a["bbMax"], "lod": a["lodDist"], "kind": kind}
    return out


def export(source, out, kind: str, model: str | None = None) -> dict:
    """A map file, or every ymap of a resource that places props."""
    from . import check
    found = check.files(source) if Path(source).is_dir() else {"ymap": {"": source}}
    maps = list(found.get("ymap", {}).values())
    if not maps:
        raise ForgeError(f"no .ymap in {source}", "give a map resource or a map file")
    scene = places.Scene()
    for f in maps:
        try:
            part = places.read(f, model)
        except ForgeError:
            if len(maps) == 1:
                raise
            continue
        scene.items += part.items
        scene.skipped += part.skipped
    if not scene.items:
        raise ForgeError(f"no ymap in {source} places a prop", "the furniture of an interior is in its ytyp: fivemforge map info <resource> --full")
    own = {f"hash_{joaat(n):08X}": n for ext in ("ydr", "yft") for n in found.get(ext, ())}   # a ymap holds hashes, the files have the names
    for i in scene.items:
        i.model = own.get(i.model, i.model)
    path = places.write(scene, out, kind)
    return {"file": path, "format": kind, "objects": len(scene.items), **({"skipped": dict(scene.skipped)} if scene.skipped else {})}

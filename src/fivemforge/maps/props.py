"""map prop: a mesh from any tool (glb, gltf, obj, fbx, blend) as a streamable prop.

    made = convert("stall.glb", "abc_stall", folder, height=2.4)     # {"archetype", "xml", "textures", "report", "notes"}
    generate("stall.glb", "abc_stall", out)                           # a finished resource

blender/prop.py reads the file and returns triangles, images and collision; the ydr is written here. The glTF front (+Z) ends up at -Y.
"""
from __future__ import annotations

import array
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .. import blend, budgets, rage
from ..util import ForgeError
from . import bounds, build, drawable, geo, meta
from .package import Out, clean_name, only

FORMATS = (".glb", ".gltf", ".obj", ".fbx", ".blend")
DEFAULTS = {"scale": 1.0, "height": None, "turn": 0.0, "origin": "base", "lod": None, "triangles": 15000, "lods": 0, "collision": "auto",
            "collision_triangles": 400, "material": "DEFAULT", "dynamic": False, "texture": 1024, "directx": False}
CHOICES = {"origin": ("base", "centre", "keep"), "collision": ("auto", "box", "convex", "mesh", "none")}
# of the game's own 12,187 prop files: half are below the first, about nine in ten below the second, 99 in 100 below the third
USUAL = {"triangles": budgets.limits("prop", "triangles"), "draw_calls": budgets.limits("prop", "draw_calls"), "mebibytes": budgets.limits("prop", "mib")}
MOVABLE, FIXED = build.AMBIENT | build.DYNAMIC, build.STATIC


def options(d: dict, where: str) -> dict:
    only(d, DEFAULTS, where)
    out = {**DEFAULTS, **{k: v for k, v in d.items() if v is not None}}
    for k, allowed in CHOICES.items():
        if out[k] not in allowed:
            raise ForgeError(f"{where}: {k} {out[k]!r} does not exist", "one of " + ", ".join(allowed))
    for k in ("scale", "height", "lod", "triangles", "texture", "collision_triangles"):
        if out[k] is not None and not (isinstance(out[k], (int, float)) and not isinstance(out[k], bool) and out[k] > 0):
            raise ForgeError(f"{where}: {k} has to be a number above 0, not {out[k]!r}", "leave it out for the default")
    if not isinstance(out["lods"], int) or not 0 <= out["lods"] <= 4:
        raise ForgeError(f"{where}: lods is a number from 1 to 4", "leave it out and the triangle count decides")
    if out["collision_triangles"] > bounds.VERTEX_LIMIT:
        raise ForgeError(f"{where}: {out['collision_triangles']} collision triangles do not fit one mesh", "a few hundred are plenty for a prop")
    out["material"] = str(out["material"]).upper()
    bounds.material_id(out["material"])
    return out


def lod_distance(diagonal: float) -> float:
    """What the game's own props of that size use, in the middle."""
    return float(round(min(500.0, max(45.0, 45 + 14 * diagonal)) / 5) * 5)


@dataclass
class Model:
    """A mesh file as a drawable, before it is given a place in a resource."""
    drawable: drawable.Drawable
    read: dict            # what blender/prop.py says
    notes: list
    textures: Path        # folder that holds <name>/*.dds
    materials: dict       # name in the file, small letters: Shader

    @property
    def box(self) -> tuple:
        return self.drawable.box()[:2]


def model_of(path, name: str, folder, o: dict) -> Model:
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no file {path}", "check the path")
    if path.suffix.lower() not in FORMATS:
        raise ForgeError(f"{path.name}: {path.suffix or 'no extension'} is not a mesh this reads", "export it as " + ", ".join(FORMATS))
    work = Path(folder) / f"{name}_work"
    keys = ("scale", "height", "turn", "origin", "triangles", "lods", "collision", "collision_triangles", "directx", "dynamic")
    r = blend.run("prop.py", {"file": str(path.resolve()), "out": str(work), **{k: o[k] for k in keys}})
    notes = list(r["notes"]) + _unlit(path)
    model = drawable.Drawable(name)
    textures = Path(folder) / f"{name}_textures"
    shaders = [_shader(p, name, work, textures / name, model.textures, o["texture"]) for p in r["parts"]]
    for lod, rows in r["geometry"].items():
        for row in rows:
            model.mesh(lod).parts[shaders[row["part"]]] = (*_arrays(work / row["file"], o), {})
    model.collision = _collision(r["collision"], o)
    return Model(model, r, notes, textures, {str(p["name"]).lower(): s for p, s in zip(r["parts"], shaders)})


def convert(path, name: str, folder, **opts) -> dict:
    o = {**DEFAULTS, **opts}
    made = model_of(path, name, folder, o)
    model, r, notes, textures = made.drawable, made.read, made.notes, made.textures
    lo, hi, _, _ = model.box()
    diagonal = geo.length(geo.sub(hi, lo))
    far = o["lod"] or lod_distance(diagonal)
    steps = {2: (0.35,), 3: (0.25, 0.55), 4: (0.2, 0.4, 0.7)}.get(len(model.lods), ())
    for lod, share in zip([n for n in drawable.LODS if n in model.lods], (*steps, None)):
        model.distances[lod] = round(far * share) if share else 9998
    a = build.archetype(name, lo, hi, far, flags=MOVABLE if o["dynamic"] else FIXED, physics=name if model.collision else "")
    size = [round(c, 2) for c in r["size"]]
    if max(size) > 60:
        notes.append(f"{max(size)} m across: if that is wrong, the file is in centimetres (--scale 0.01) or give --height in metres")
    elif max(size) < 0.03:
        notes.append(f"only {max(size)} m across: give --height in metres")
    high = sum(len(v[1]) for v in model.lods["High"].parts.values())
    if r["source_triangles"] > o["triangles"]:
        notes.append(f"reduced from {r['source_triangles']} to {o['triangles']} triangles; --triangles sets the limit")
    source = {f"{name}_{Path(i['file']).stem}": "x".join(map(str, i["size"])) for p in r["parts"] for i in p["maps"].values()}
    sizes = {t.name: "x".join(str(x) for x in rage.dds_size(t.path)[:2]) for t in model.textures}
    report = {"size": size, "triangles": model.report["triangles"], "draw_calls": len(model.lods["High"].parts),
              "materials": {p["name"]: p["shader"] for p in r["parts"]}, "lod_distance": round(far),
              "collision": r["collision"]["kind"] + (f", {sum(len(p['t']) for p in r['collision']['parts'])} triangles" if "parts" in r["collision"]
                                                     else ""),
              "textures": {t: s if s == source[t] else f"{s}, from {source[t]}" for t, s in sizes.items()}}
    if o["dynamic"] and high > USUAL["triangles"][1]:
        notes.append("a movable prop of this detail costs every client that sees it; most of the game's are below 3000 triangles")
    if r.get("moving"):
        notes.append(f"the file has an animation ({', '.join(r['moving'][:4])}): map prop makes a prop that stands still, fivemforge prop animate keeps it")
    return {"model": model, "archetype": a, "xml": model.to_xml(), "textures": textures, "report": report, "notes": notes}


def _unlit(path: Path) -> list[str]:
    """Materials with a glow picture that the file itself switches off: glTF multiplies it with emissiveFactor, and that starts at 0."""
    try:
        d = path.read_bytes() if path.suffix.lower() in (".glb", ".gltf") else b""
        doc = json.loads(d[20:20 + int.from_bytes(d[12:16], "little")] if d[:4] == b"glTF" else d or b"{}")
        dark = [m.get("name", f"material {n}") for n, m in enumerate(doc.get("materials", []))
                if "emissiveTexture" in m and not any(m.get("emissiveFactor", ()))]
    except (OSError, ValueError, AttributeError, TypeError):
        return []  # Blender has read the file, so only this note is lost
    return [f"{', '.join(dark)}: an emissiveTexture without emissiveFactor does not shine by the rules of glTF; write emissiveFactor [1, 1, 1] "
            "(Blender: Emission Strength 1)"] if dark else []


def _shader(part: dict, name: str, work: Path, folder: Path, textures: list, cap: float) -> drawable.Shader:
    maps = {}
    for sampler, image in part["maps"].items():
        texture = f"{name}_{Path(image['file']).stem}"
        maps[sampler] = texture
        limit = int(cap) if sampler != "SpecSampler" else max(int(cap) // 2, 4)
        size = texture_size(image["size"], limit)
        fmt = "BC5" if sampler == "BumpSampler" else "BC3" if sampler == "DiffuseSampler" and ("alpha" in part["shader"]
                                                                                               or "cutout" in part["shader"]) else "BC1"
        # neighbours in a palette are other colours, so smaller mips would mix them
        made = rage.dds(work / image["file"], folder, fmt, size=(size[0], size[1]), name=texture, mips=not part.get("plain"))
        textures.append(drawable.Texture(texture, made))
    values = {"specularFalloffMult": (45,)} if "spec" in part["shader"] else {"emissiveMultiplier": (3,)} if "emissive" in part["shader"] else {}
    return drawable.Shader.of(part["shader"], maps, values)


def texture_size(size, limit: int) -> list[int]:
    """Powers of two up to the limit, in the shape of the picture."""
    shrink = min(1.0, limit / max(size))
    return [min(limit, max(4, 2 ** round_log(round(n * shrink)))) for n in size]


def round_log(n: int) -> int:
    """Nearest power of two, downwards when in doubt."""
    k = max(n, 1).bit_length() - 1
    return k + (n > 1.5 * 2 ** k)


def _arrays(stem: Path, o: dict) -> tuple[list, list]:
    v, i = array.array("f"), array.array("I")
    v.frombytes(stem.with_name(stem.name + ".v").read_bytes())
    i.frombytes(stem.with_name(stem.name + ".i").read_bytes())
    verts = []
    for k in range(0, len(v), 12):
        light = v[k + 6]
        colour = (round(255 * light), round(215 * light), round(180 * light), 255)
        verts.append((tuple(v[k:k + 3]), tuple(v[k + 3:k + 6]), colour, tuple(v[k + 10:k + 12])))
    return verts, [tuple(i[k:k + 3]) for k in range(0, len(i), 3)]


def _collision(c: dict, o: dict) -> list:
    s = bounds.Surface(o["material"])
    if c["kind"] == "none":
        return []
    if c["kind"] == "box":
        return [bounds.Box(tuple(c["lo"]), tuple(c["hi"]), s)]
    out = []
    for p in c["parts"]:
        m = bounds.Mesh(convex=c["kind"] == "convex" and o["dynamic"])
        for t in p["t"]:
            m.polygon([p["v"][k] for k in t], s)
        out.append(m)
    return out


def verdict(report: dict) -> dict:
    """Each number next to what the game's own props use."""
    out = {}
    for key, (half, most, all_) in USUAL.items():
        n = report[key] if key != "triangles" else report["triangles"]["High"]
        word = "usual" if n <= most else "heavy" if n <= all_ else "heavier than 99 in 100 game props"
        out[key] = f"{n} ({word}; half of the game's have up to {half}, nine in ten up to {most})"
    return out


def generate(source, name: str, out, *, edition: str = "both", keep_xml=None, force: bool = False, **opts) -> dict:
    o = options(opts, "map prop")
    name = clean_name(name)
    pack = Out(out, name, edition, keep_xml, force)
    with tempfile.TemporaryDirectory(prefix="forge-prop-") as td:
        made = convert(source, name, Path(td), **o)
        pack.add(f"{name}.ydr", made["xml"], made["textures"])
        pack.add(f"{name}.ytyp", meta.to_xml(meta.new("CMapTypes", name=name, archetypes=[made["archetype"]])))
        pack.ityps.append(name)
        result = pack.write()
    head = rage.header(Path(out) / "stream" / f"{name}.ydr")
    made["report"]["mebibytes"] = round((head["virtual"] + head["physical"]) / 1048576, 2)
    if made["report"]["mebibytes"] > USUAL["mebibytes"][1] and head["physical"] > head["virtual"]:
        made["notes"].append(f"{head['physical'] / 1048576:.1f} MiB are textures: --texture {o['texture'] // 2} takes about three quarters off")
    return {"model": name, **made["report"], "budget": verdict(made["report"]), **result, **({"notes": made["notes"]} if made["notes"] else {})}

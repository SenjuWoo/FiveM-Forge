"""Weapon models: a user's ydr and ytd put in place, or any mesh converted with the base weapon's skeleton.

    made = convert(source, skeleton, "w_ar_mygun", stream, picture=...)      # glb, fbx, obj, blend ... -> ydr, _hi.ydr, ytd, magazine
    made = adopt(source, "w_ar_mygun", stream)                                # files that already are game assets

The files are for Legacy; `fivemforge asset convert <resource> --to enhanced` makes the Enhanced ones from them.
"""
from __future__ import annotations

import array
import math
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import blend, rage
from ..maps.drawable import Texture, dictionary_xml, tangents
from ..maps.meta import num
from ..util import ForgeError, joaat, read_text, write_text

MESHES = (".glb", ".gltf", ".fbx", ".obj", ".ply", ".stl", ".blend")
ATTACH = {"clip": "AAPClip", "suppressor": "AAPSupp", "scope": "AAPScop", "grip": "AAPGrip", "flashlight": "AAPFlsh"}
MAIN, PLAIN = "RotX, RotY, RotZ, TransX, TransY, TransZ, Unk0", "RotX, RotY, RotZ, TransX, TransY, TransZ"
VERTICES = 65535


# ---- small maths ---------------------------------------------------------------------------------------------------------

def _turn(q, v):
    x, y, z, w = q
    t = (2 * (y * v[2] - z * v[1]), 2 * (z * v[0] - x * v[2]), 2 * (x * v[1] - y * v[0]))
    return (v[0] + w * t[0] + y * t[2] - z * t[1], v[1] + w * t[1] + z * t[0] - x * t[2], v[2] + w * t[2] + x * t[1] - y * t[0])


def _join(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def world(bones: list) -> dict[str, tuple]:
    """{bone name: (position, rotation)} in model space. Rows are [name, tag, parent, x, y, z, qx, qy, qz, qw, main]."""
    out = []
    for b in bones:
        p, q = tuple(b[3:6]), tuple(b[6:10])
        if b[2] >= 0:
            pp, pq = out[b[2]]
            p, q = tuple(a + c for a, c in zip(pp, _turn(pq, p))), _join(pq, q)
        out.append((p, q))
    return {b[0]: w for b, w in zip(bones, out)}


def moved(bones: list, points: dict) -> list:
    """The skeleton with some bones at other places; children of a moved bone keep their own place."""
    at = world(bones)
    want = {n: next((p for k, p in points.items() if k.lower() == n.lower()), at[n][0]) for n in at}
    out = []
    for b in bones:
        b = list(b)
        if b[2] >= 0:
            parent = bones[b[2]][0]
            q = at[parent][1]
            d = tuple(a - c for a, c in zip(want[b[0]], want[parent]))
            b[3:6] = [round(x, 6) for x in _turn((-q[0], -q[1], -q[2], q[3]), d)]
        out.append(b)
    return out


# ---- writing ---------------------------------------------------------------------------------------------------------------

def _skeleton(bones: list, sig: list) -> str:
    rows = []
    for i, (name, tag, parent, x, y, z, qx, qy, qz, qw, main) in enumerate(bones):
        sibling = next((k for k in range(i + 1, len(bones)) if bones[k][2] == parent and parent >= 0), -1)
        rows.append(f'<Item><Name>{name}</Name><Tag value="{tag}"/><Index value="{i}"/><ParentIndex value="{parent}"/><SiblingIndex value="{sibling}"/>'
                    f'<Flags>{MAIN if main else PLAIN}</Flags><Translation x="{num(x)}" y="{num(y)}" z="{num(z)}"/>'
                    f'<Rotation x="{num(qx)}" y="{num(qy)}" z="{num(qz)}" w="{num(qw)}"/><Scale x="1" y="1" z="1"/>'
                    f'<TransformUnk x="0" y="{num(4 * qw * qw)}" z="{num(1 - 4 * qw * qw)}" w="0"/></Item>\n')
    head = "".join(f'<{k} value="{v}"/>' for k, v in zip(("Unknown1C", "Unknown50", "Unknown54", "Unknown58"), sig))
    return f"<Skeleton>{head}<Bones>\n{''.join(rows)}</Bones></Skeleton>\n"


def _shader(t: dict) -> str:
    rows = [f'<Item name="{s}" type="Texture"><Name>{t[k]}</Name></Item>' for s, k in (("DiffuseSampler", "diffuse"), ("BumpSampler", "normal"), ("SpecSampler", "spec"))]
    values = {"HardAlphaBlend": (1,), "useTessellation": (0,), "wetnessMultiplier": (1,), "bumpiness": (1,), "specMapIntMask": (1, 0, 0), "specularIntensityMult": (0.6,),
              "specularFalloffMult": (40,), "specularFresnel": (0.75,)}
    rows += [f'<Item name="{k}" type="Vector" x="{v[0]}" y="{(*v, 0)[1]}" z="{(*v, 0, 0)[2]}" w="0"/>' for k, v in values.items()]
    preset, bucket = ("normal_spec_cutout", 3) if t.get("alpha") else ("normal_spec", 0)  # both are presets of one shader
    return f'<Item><Name>normal_spec</Name><FileName>hash_{joaat(preset + ".sps"):08X}</FileName><RenderBucket value="{bucket}"/><Parameters>\n' + "\n".join(rows) + "</Parameters></Item>\n"


def _read(folder: Path, g: dict, shift) -> tuple[list, list]:
    raw = (folder / g["file"]).read_bytes()
    n = g["vertices"] * 32
    f, i = array.array("f"), array.array("I")
    f.frombytes(raw[:n])
    i.frombytes(raw[n:])
    verts = [((f[k] - shift[0], f[k + 1] - shift[1], f[k + 2] - shift[2]), tuple(f[k + 3:k + 6]), None, tuple(f[k + 6:k + 8])) for k in range(0, len(f), 8)]
    return verts, list(zip(i[::3], i[1::3], i[2::3]))


def _geometry(shader: int, bone: int, count: int, verts: list, tris: list) -> str:
    lo, hi = [min(v[0][k] for v in verts) for k in range(3)], [max(v[0][k] for v in verts) for k in range(3)]
    rows = []
    for (p, n, _, uv), t in zip(verts, tangents(verts, tris)):
        rows.append(f"{p[0]:.6g} {p[1]:.6g} {p[2]:.6g}   0 0 255 0   0 0 {bone} 0   {n[0]:.5g} {n[1]:.5g} {n[2]:.5g}   255 255 255 255   {uv[0]:.6g} {uv[1]:.6g}   "
                    f"{t[0]:.5g} {t[1]:.5g} {t[2]:.5g} {t[3]:.0f}")
    box = "".join(f'<BoundingBox{n} x="{num(b[0])}" y="{num(b[1])}" z="{num(b[2])}" w="{num(b[0])}"/>' for n, b in (("Min", lo), ("Max", hi)))
    return (f'<Item><ShaderIndex value="{shader}"/>{box}<BoneIDs>{", ".join(map(str, range(count)))}</BoneIDs>\n<VertexBuffer><Flags value="0"/><Layout type="GTAV1"><Position/>'
            '<BlendWeights/><BlendIndices/><Normal/><Colour0/><TexCoord0/><Tangent/></Layout><Data>\n' + "\n".join(rows) + "\n</Data></VertexBuffer>\n<IndexBuffer><Data>\n"
            + "\n".join(" ".join(f"{a} {b} {c}" for a, b, c in tris[i:i + 8]) for i in range(0, len(tris), 8)) + "\n</Data></IndexBuffer></Item>\n")


def _bound(lo, hi) -> str:
    """One box in a composite, with the material and flags of the game's own weapons."""
    mid, half = [(a + b) / 2 for a, b in zip(lo, hi)], [max((b - a) / 2, 0.008) for a, b in zip(lo, hi)]
    r, vol = math.hypot(*half), 8 * half[0] * half[1] * half[2]
    inertia = [vol * (half[1] ** 2 + half[2] ** 2) / 3, vol * (half[0] ** 2 + half[2] ** 2) / 3, vol * (half[0] ** 2 + half[1] ** 2) / 3]

    def part(at, material, margin):
        def v(tag, p):
            return f'<{tag} x="{num(p[0])}" y="{num(p[1])}" z="{num(p[2])}"/>'
        return (v("BoxMin", [a - h for a, h in zip(at, half)]) + v("BoxMax", [a + h for a, h in zip(at, half)]) + v("BoxCenter", at) + v("SphereCenter", at)
                + f'<SphereRadius value="{num(r)}"/><Margin value="{num(margin)}"/><Volume value="{num(vol)}"/>' + v("Inertia", inertia)
                + f'<MaterialIndex value="{material}"/>' + "".join(f'<{t} value="0"/>' for t in ("MaterialColourIndex", "ProceduralID", "RoomID", "PedDensity", "UnkFlags", "PolyFlags"))
                + '<UnkType value="1"/>')
    return ('<Bounds type="Composite">' + part(mid, 0, 0) + '<Children>\n<Item type="Box">' + part((0, 0, 0), 58, 0.005)
            + f"<CompositeTransform>\n1 0 0 0\n0 1 0 0\n0 0 1 0\n{num(mid[0])} {num(mid[1])} {num(mid[2])} 1\n</CompositeTransform>"
            "<CompositeFlags1>MAP_WEAPON, MAP_DYNAMIC, MAP_ANIMAL, MAP_COVER, MAP_VEHICLE</CompositeFlags1><CompositeFlags2>VEHICLE_NOT_BVH, VEHICLE_BVH, PED, RAGDOLL, ANIMAL, "
            "ANIMAL_RAGDOLL, OBJECT, PLANT, PROJECTILE, EXPLOSION, FORKLIFT_FORKS, TEST_WEAPON, TEST_CAMERA, TEST_AI, TEST_SCRIPT, TEST_VEHICLE_WHEEL, GLASS</CompositeFlags2>"
            "</Item></Children></Bounds>\n")


def drawable(name: str, folder: Path, geoms: list, textures: dict, bones: list, sig: list, shift=(0, 0, 0), bound: bool = True) -> tuple[str, dict]:
    """CodeWalker XML of one weapon model; every vertex hangs on Gun_Main_Bone, or on the root of an attachment."""
    bone = next((i for i, b in enumerate(bones) if b[0].lower() == "gun_main_bone"), 0)
    used = list(dict.fromkeys(g["material"] for g in geoms))
    parts = []
    for g in geoms:
        if g["vertices"] > VERTICES:
            raise ForgeError(f"{name}: material {g['material']} has {g['vertices']} vertices, a model part holds {VERTICES}", "lower --triangles")
        parts.append((used.index(g["material"]), *_read(folder, g, shift)))
    points = [v[0] for _, vs, _ in parts for v in vs]
    lo, hi = [min(p[k] for p in points) for k in range(3)], [max(p[k] for p in points) for k in range(3)]
    mid = [(a + b) / 2 for a, b in zip(lo, hi)]
    radius = max(math.dist(p, mid) for p in points)
    mask = sum({1 << (3 if textures[m].get("alpha") else 0) for m in used})  # a bit for each render bucket, see _shader
    dist = "".join(f'<LodDist{k} value="9998"/>' for k in ("High", "Med", "Low", "Vlow")) + f'<FlagsHigh value="{mask}"/><FlagsMed value="0"/><FlagsLow value="0"/><FlagsVlow value="0"/>'
    xml = [f'<?xml version="1.0" encoding="UTF-8"?>\n<Drawable>\n<Name>{name}.#dr</Name>\n',
           "".join(f'<{t} x="{num(p[0])}" y="{num(p[1])}" z="{num(p[2])}"/>' for t, p in (("BoundingSphereCenter", mid), ("BoundingBoxMin", lo), ("BoundingBoxMax", hi))),
           f'<BoundingSphereRadius value="{num(radius)}"/>{dist}\n<ShaderGroup><Shaders>\n', *(_shader(textures[m]) for m in used), "</Shaders></ShaderGroup>\n",
           _skeleton(bones, sig),
           f'<DrawableModelsHigh><Item><RenderMask value="255"/><Flags value="1"/><HasSkin value="1"/><BoneIndex value="0"/><Unknown1 value="{len(bones)}"/><Geometries>\n',
           *(_geometry(s, bone, len(bones), v, t) for s, v, t in parts), "</Geometries></Item></DrawableModelsHigh>\n", _bound(lo, hi) if bound else "", "<Lights/>\n</Drawable>\n"]
    return "".join(xml), {"min": [round(x, 4) for x in lo], "max": [round(x, 4) for x in hi], "triangles": sum(len(t) for _, _, t in parts), "vertices": len(points)}


def _bin(xml: Path, out: Path) -> None:
    r = rage.to_bin(xml, out)
    if r.get("not_imported"):
        raise ForgeError(f"{out.name}: fields were lost: {', '.join(map(str, r['not_imported'][:6]))}", "report it: a forge bug", code=3)


def _same(xml: Path, binary: Path, td: Path) -> None:
    """Convert back and compare what the game will read with what was written."""
    back = td / f"{binary.stem}.back.ydr.xml"
    rage.to_xml(binary, back)
    a, b = (ET.parse(p).getroot() for p in (xml, back))

    def told(t):
        return ([x.text for x in t.iterfind("Skeleton/Bones/Item/Name")], [x.get("value") for x in t.iterfind("Skeleton/Bones/Item/Tag")],
                [len(x.findtext("IndexBuffer/Data").split()) for x in t.iterfind(".//Geometries/Item")],
                [len(x.findtext("VertexBuffer/Data").strip().split("\n")) for x in t.iterfind(".//Geometries/Item")],
                [x.text.lower() for x in t.iterfind(".//Shaders/Item/Parameters/Item/Name")], t.find("Bounds") is not None)
    if told(a) != told(b):
        raise ForgeError(f"{binary.name} does not read back as it was written", "report it: a forge bug", code=3)


def convert(source: Path, skeleton: dict, name: str, stream: Path, picture: Path | None = None, part: str = "", triangles: int = 0, texture: int = 1024, magazine: str = "",
            **place) -> dict:
    """`part`: "" for a weapon, else the kind of attachment. `place`: forward, up, length, scale, offset, directx (weapon_mesh.py)."""
    source = Path(source)
    if source.suffix.lower() not in MESHES:
        raise ForgeError(f"{source.name}: not a mesh the forge reads", f"use {', '.join(MESHES)}, or a finished .ydr")
    if not source.is_file():
        raise ForgeError(f"no file {source}", "check the path")
    if texture not in (128, 256, 512, 1024, 2048):
        raise ForgeError(f"--texture {texture}: use 256, 512, 1024 or 2048", "vanilla weapons have 512 to 2048")
    bones, sig = skeleton["bones"], skeleton["sig"]
    size = [b - a for a, b in zip(skeleton["min"], skeleton["max"])]
    axis = 2 if size[2] > size[0] and not part else 0
    hi = triangles or (4000 if part else 12000)
    if not 100 <= hi <= 60000:
        raise ForgeError(f"--triangles {hi}: use 100 to 60000", "the game's own close-up models have 3000 to 12000")
    at = {n: list(p) for n, (p, _) in world(bones).items()}
    with tempfile.TemporaryDirectory(prefix="forge-weapon-") as t:
        td = Path(t)
        mesh = blend.run("weapon_mesh.py", {"file": str(source.resolve()), "out": str(td), "base": {"min": skeleton["min"], "max": skeleton["max"]}, "axis": axis, "hi": hi,
                                            "low": max(100, hi // 4), "texture": texture, "one_part": bool(part or not magazine), "marks": at,
                                            "picture": str(Path(picture).resolve()) if picture else "", **{k: v for k, v in place.items() if v}})
        known = {b[0].lower() for b in bones}
        unknown = sorted(n for n in mesh["points"] if n.lower() not in known)
        points = {n: p for n, p in mesh["points"].items() if n.lower() in known}
        body = mesh["parts"]["body"]
        if axis == 0 and not part and "Gun_Muzzle" in at and "gun_muzzle" not in {n.lower() for n in points} and (place.get("length") or place.get("scale")):
            points["Gun_Muzzle"] = [body["max"][0], at["Gun_Muzzle"][1], at["Gun_Muzzle"][2]]
        bones = moved(bones, points) if points else bones
        textures, files, dds = {}, [], td / name
        for i, row in enumerate(mesh["textures"]):
            suffix = "" if len(mesh["textures"]) == 1 else f"_{i + 1}"
            names = {"diffuse": f"{name}{suffix}", "normal": f"{name}{suffix}_n", "spec": f"{name}{suffix}_s"}
            for k, n in names.items():
                files.append(Texture(n, rage.dds(td / row[k], dds, fmt="BC7" if k == "normal" or k == "diffuse" and row["alpha"] else "BC1", name=n)))
            textures[row["name"]] = {**names, "alpha": row["alpha"]}
        stream.mkdir(parents=True, exist_ok=True)
        write_text(td / f"{name}.ytd.xml", dictionary_xml(files))
        _bin(td / f"{name}.ytd.xml", stream / f"{name}.ytd")
        out = {"files": [f"{name}.ytd"], "models": {}, "textures": [f.name for f in files], "placed": {k: mesh[k] for k in ("forward", "decided", "scale")}}

        def put(model, geoms, skel, sig, shift, bound):
            xml, told = drawable(model, td, geoms, textures, skel, sig, shift, bound)
            write_text(td / f"{model}.ydr.xml", xml)
            _bin(td / f"{model}.ydr.xml", stream / f"{model}.ydr")
            _same(td / f"{model}.ydr.xml", stream / f"{model}.ydr", td)
            out["models"][model] = told
            out["files"].append(f"{model}.ydr")
        put(name, body["low"], bones, sig, (0, 0, 0), True)
        put(f"{name}_hi", body["hi"], bones, sig, (0, 0, 0), False)
        if "magazine" in mesh["parts"]:
            clip = next((p for n, (p, _) in world(bones).items() if n.lower() == "wapclip"), None)
            if clip is None:
                raise ForgeError("the base weapon has no WAPClip bone, so a separate magazine has nowhere to go", "join the magazine with the body, or choose another base")
            put(magazine, mesh["parts"]["magazine"]["low"], [["AAPClip", 0, -1, 0, 0, 0, 0, 0, 0, 1, 0]], [0, 0, 0, 0], clip, True)
            shutil.copyfile(stream / f"{name}.ytd", stream / f"{magazine}.ytd")  # it uses the gun's textures under its own dictionary name
            out["files"].append(f"{magazine}.ytd")
            out["magazine"] = magazine
        notes = []
        if not body["uv"]:
            notes.append("the mesh has no UV map, so its textures cannot show; unwrap it first")
        if unknown:
            notes.append(f"points that are no bone of the base weapon were ignored: {', '.join(unknown)}")
        if points:
            out["bones_moved"] = sorted(points)
        if body["source_triangles"] > hi:
            notes.append(f"the body had {body['source_triangles']} triangles and was reduced to {hi}; --triangles changes that")
        if all(not r["from_images"] for r in mesh["textures"]):
            notes.append("the materials hold no image textures: plain colours were written; bake procedural materials to images first")
        if notes:
            out["notes"] = notes
        if picture:
            out["picture"] = str(picture)
        if mesh.get("blender_warnings"):
            out["blender_warnings"] = mesh["blender_warnings"][:5]
        return out


def facts(ydr: Path) -> dict:
    """Bones, textures and size of a ydr. Reads the whole file through the converter."""
    with tempfile.TemporaryDirectory(prefix="forge-weapon-") as td:
        x = Path(td) / f"{ydr.stem}.ydr.xml"
        rage.to_xml(ydr, x)
        t = ET.fromstring(read_text(x))

    def box(tag):
        e = t.find(tag)
        return [round(float(e.get(k)), 4) for k in "xyz"] if e is not None else [0, 0, 0]
    inside = {x.text.lower() for x in t.iterfind("ShaderGroup/TextureDictionary/Item/Name") if x.text}
    names = {x.text.lower() for x in t.iterfind("ShaderGroup/Shaders/Item/Parameters/Item/Name") if x.text}
    return {"bones": [x.text for x in t.iterfind("Skeleton/Bones/Item/Name")], "min": box("BoundingBoxMin"), "max": box("BoundingBoxMax"),
            "textures": sorted(names - inside), "embedded": sorted(inside), "triangles": sum(len(x.text.split()) // 3 for x in t.iterfind("DrawableModelsHigh//IndexBuffer/Data") if x.text)}


def adopt(source: Path, name: str, stream: Path) -> dict:
    """Copy finished game files under the weapon's names: a .ydr with its neighbours, or a folder that holds them."""
    source = Path(source)
    ydrs = sorted(source.glob("*.ydr")) if source.is_dir() else [source] if source.is_file() else []
    if not ydrs:
        raise ForgeError(f"no .ydr in {source}", "give a .ydr, a folder with one, or a mesh (glb, fbx, obj, blend)")
    body = [p for p in ydrs if not re.search(r"(?i)(_hi|_mag\d*|_clip\d*)$", p.stem)]
    if len(body) != 1:
        raise ForgeError(f"{source} has {len(body)} models that could be the weapon", "give the weapon's .ydr itself: " + ", ".join(p.name for p in ydrs[:12]))
    old, folder = body[0].stem, body[0].parent
    stream.mkdir(parents=True, exist_ok=True)
    out = {"files": [], "models": {}}
    have = {p.name.lower(): p for p in folder.iterdir()}
    for suffix, ext in (("", ".ydr"), ("_hi", ".ydr"), ("", ".ytd"), ("+hi", ".ytd")):
        p = have.get(f"{old}{suffix}{ext}".lower())
        if p:
            shutil.copyfile(p, stream / f"{name}{suffix}{ext}")
            out["files"].append(f"{name}{suffix}{ext}")
    mags = [p for p in have.values() if p.suffix.lower() == ".ydr" and re.fullmatch(re.escape(old) + r"_(mag|clip)\d*", p.stem, re.I)]
    if mags:
        m = min(mags, key=lambda p: p.stem.lower())
        out["magazine"] = f"{name}_mag1"
        shutil.copyfile(m, stream / f"{name}_mag1.ydr")
        own = have.get(f"{m.stem}.ytd".lower()) or have.get(f"{old}.ytd".lower())
        if own:
            shutil.copyfile(own, stream / f"{name}_mag1.ytd")
        out["files"] += [f"{name}_mag1.ydr", *([f"{name}_mag1.ytd"] if own else [])]
        if len(mags) > 1:
            out["notes"] = [f"{len(mags) - 1} more magazine models were left out: {', '.join(p.name for p in mags if p != m)}; add them with fivemforge weapon part"]
    out["models"][name] = {k: v for k, v in facts(stream / f"{name}.ydr").items() if k != "bones"}
    return out

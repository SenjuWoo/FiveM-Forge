"""Writes clothing models (.ydd) straight from vertex arrays: no Blender add-on, no template file.

    geo = Geometry("cloth", positions, normals, uvs, triangles, weights=[[(bone, weight), ...], ...])
    write("jbib_000_u", {"high": [geo], "medium": [...], "low": [...]}, {"normal": png, "specular": png}, out.ydd)

Shaders, parameters, vertex layouts and vertex colours are what Rockstar's own freemode clothing uses (measured on 830
retail models). Positions of a component are in ped space: metres, Z up, facing -Y, left is +X, soles at z = -1. Props are
relative to the bone they hang on; skeleton.py converts.
"""

from __future__ import annotations

import math
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import rage
from ..util import ForgeError
from . import images

# material kind -> shader per LOD: (name, sps file, render bucket)
OPAQUE, CUTOUT = ("ped_default", "ped_default.sps", 0), ("ped_default", "ped_default_cutout.sps", 3)
MATERIALS = {
    "cloth": (("ped", "ped.sps", 0), OPAQUE),
    "cutout": (CUTOUT, CUTOUT),  # lace, nets, torn edges: hard transparent edge
    "alpha": (("ped_alpha", "ped_alpha.sps", 1), CUTOUT),  # sheer fabric, glasses
    "decal": (("ped_decal", "ped_decal.sps", 2), ("ped_decal", "ped_decal.sps", 2)),
    "emissive": (("ped_emissive", "ped_emissive.sps", 0), OPAQUE),
    "hair": (("ped_hair_spiked", "ped_hair_spiked.sps", 3), CUTOUT),
}
_COMMON = [
    ("envEffFatThickness", (25, 25)),
    ("specularIntensityMult", (0.125,)),
    ("specularFalloffMult", (100,)),
    ("specularFresnel", (0.97,)),
    ("bumpiness", (1,)),
    ("detailSettings", (0, 0, 24)),
    ("StubbleControl", (2, 0.6)),
]
# What the near level of most of the game's own clothes has (59 of 76 freemode items measured): the map says how much shines, not this
# number, and the blue and alpha of the map put the grain of cloth or skin on it.
_NEAR = {"specularIntensityMult": (1,), "specularFalloffMult": (250,), "specularFresnel": (0.96,), "detailSettings": (0.1, 0.75, 40)}
_WAVE = [("umGlobalParams", (0.0025, 0.0025, 7, 7))]
_SIMPLE = [
    ("DiffuseSampler", "diffuse"),
    ("TextureSamplerDiffPal", None),
    ("VolumeSampler", "givemechecker"),
    ("BumpSampler", None),
    ("SpecSampler", None),
    _COMMON[0],
    ("specMapIntMask", (1,)),
    *_COMMON[1:],
]
_FULL = [
    ("DiffuseSampler", "diffuse"),
    ("TextureSamplerDiffPal", None),
    ("VolumeSampler", "givemechecker"),
    ("BumpSampler", "normal"),
    ("SpecSampler", "specular"),
    *_WAVE,
    *_COMMON,
]
PARAMETERS = {
    "ped": [(k, _NEAR.get(k, v)) for k, v in _FULL],
    "ped_default": _SIMPLE,
    "ped_decal": _SIMPLE,
    "ped_alpha": [p for p in _FULL if p[0] != "VolumeSampler"],
    "ped_emissive": [*_FULL[:-2], ("emissiveMultiplier", (1,)), *_FULL[-2:]],
    "ped_hair_spiked": [
        ("DiffuseSampler", "diffuse"),
        ("TextureSamplerDiffPal", None),
        ("AnisoNoiseSpecSampler", "givemechecker"),
        ("BumpSampler", "normal"),
        ("SpecSampler", "specular"),
        *_WAVE,
        ("AnisotropicAlphaBias", (1,)),
        ("envEffFatThickness", (25, 25)),
        ("orderNumber", (0,)),
        ("specularIntensityMult", (1,)),
        ("specularFalloffMult", (50,)),
        ("specularFresnel", (0.98,)),
        ("bumpiness", (0.65,)),
        ("specularNoiseMapUVScaleFactor", (3, 2, 4, 2)),
        ("anisotropicSpecularColour", (0.05, 0.05, 0.05, 1)),
        ("anisotropicSpecularExponent", (16, 32)),
        ("anisotropicSpecularIntensity", (0.03, 0.05)),
        ("detailSettings", (0.1, 0.75, 40)),
        ("StubbleControl", (2, 0.6)),
    ],
}
TUNED = {"specularIntensityMult", "specularFalloffMult", "specularFresnel", "bumpiness", "emissiveMultiplier"}
SHADE, WIND, GLOW = (255, 128, 0, 255), (0, 0, 0, 0), (255, 186, 255, 255)  # Colour0, Colour1, Colour0 of emissive parts
SMALL = {"ped_default"}  # layout without second UV and tangents
NO_UV2 = {"ped_hair_spiked", "ped_hair_cutout_alpha"}
# A map for what has none, as 4x4 pixels: the specular one is that of a plain shirt of the game. Alpha 0 = no grain.
FLAT = {"normal": (128, 128, 255, 255), "specular": (22, 30, 58, 0)}
GRAIN = {"jbib", "lowr", "accs"}  # slots that are cloth all over, where the grain of a shirt is right
LOD_TAGS = {"high": "High", "medium": "Medium", "low": "Low", "verylow": "VeryLow"}
BONES = 128


@dataclass
class Geometry:
    material: str
    positions: list
    normals: list
    uvs: list  # v runs downwards, 0 = top of the image
    triangles: list  # flat index list
    weights: list | None = None  # per vertex [(bone index, weight)]; None = rigid (props)
    uvs2: list | None = None  # body zone map, see skeleton.py
    tangents: list | None = None  # x, y, z, sign
    colours: list | None = None  # Colour0 per vertex; None = the neutral orange
    sway: list | None = None  # Colour1 per vertex; None = none
    tuning: dict = field(default_factory=dict)  # shader numbers that differ from the defaults


def bytes_of(weights: list) -> tuple[tuple, tuple]:
    """Up to four influences as the file stores them: bytes that add up to 255, the strongest in the third slot, then 2, 1, 4."""
    best = sorted(((w, b) for b, w in weights if w > 0), reverse=True)[:4]
    total = sum(w for w, _ in best)
    if not best or total <= 0:
        raise ForgeError("a vertex has no bone weight", "every vertex of a component needs at least one bone")
    parts = [int(w / total * 255) for w, _ in best]
    parts[0] += 255 - sum(parts)
    ws, bs = [0] * 4, [0] * 4
    for slot, p, (_, b) in zip((2, 1, 0, 3), parts, best):
        if p:
            ws[slot], bs[slot] = p, b
    return tuple(ws), tuple(bs)


def _n(x) -> str:
    return f"{x:.6g}"


def _shader(kind: str, lod: str) -> tuple:
    return MATERIALS[kind][0 if lod == "high" else 1]


def tangents(g: Geometry) -> list:
    """Per vertex tangents from the UVs, with the handedness in the fourth number."""
    n = len(g.positions)
    tan, bit = [[0.0] * 3 for _ in range(n)], [[0.0] * 3 for _ in range(n)]
    for i in range(0, len(g.triangles), 3):
        a, b, c = g.triangles[i : i + 3]
        e1, e2 = [[g.positions[k][j] - g.positions[a][j] for j in range(3)] for k in (b, c)]
        (u1, v1), (u2, v2) = [[g.uvs[k][j] - g.uvs[a][j] for j in range(2)] for k in (b, c)]
        det = u1 * v2 - u2 * v1
        if abs(det) < 1e-12:
            continue
        for k in (a, b, c):
            for j in range(3):
                tan[k][j] += (e1[j] * v2 - e2[j] * v1) / det
                bit[k][j] += (e2[j] * u1 - e1[j] * u2) / det
    out = []
    for i in range(n):
        nx, ny, nz = g.normals[i]
        t = tan[i]
        d = nx * t[0] + ny * t[1] + nz * t[2]
        t = [t[0] - nx * d, t[1] - ny * d, t[2] - nz * d]
        length = math.hypot(*t)
        if length < 1e-9:
            t = [1.0, 0.0, 0.0] if abs(nx) < 0.9 else [0.0, 1.0, 0.0]
            length = 1.0
        t = [x / length for x in t]
        cross = (ny * t[2] - nz * t[1], nz * t[0] - nx * t[2], nx * t[1] - ny * t[0])
        out.append((*t, -1.0 if sum(x * y for x, y in zip(cross, bit[i])) >= 0 else 1.0))  # v runs down, so the sign is flipped; as on retail models
    return out


def _geometry(g: Geometry, index: int, lod: str) -> str:
    n = len(g.positions)
    if not n or not g.triangles:
        raise ForgeError(f"a {lod} geometry is empty", "check the mesh")
    if n > 65535:
        raise ForgeError(f"{n:,} vertices in one material; the format holds 65,535", "reduce the mesh; clothing rarely needs more than 15,000")
    name = _shader(g.material, lod)[0]
    skinned = g.weights is not None
    layout = ["Position", *(["BlendWeights", "BlendIndices"] if skinned else []), "Normal", "Colour0", "Colour1", "TexCoord0"]
    if name not in SMALL:
        layout += ["Tangent"] if name in NO_UV2 else ["TexCoord1", "Tangent"]
    tan = (g.tangents or tangents(g)) if "Tangent" in layout else None
    shade = GLOW if g.material == "emissive" else SHADE
    rows = []
    for i in range(n):
        parts = [" ".join(map(_n, g.positions[i]))]
        if skinned:
            w, b = bytes_of(g.weights[i])
            parts += [" ".join(map(str, w)), " ".join(map(str, b))]
        parts += [
            " ".join(map(_n, g.normals[i])),
            " ".join(map(str, g.colours[i] if g.colours else shade)),
            " ".join(map(str, g.sway[i] if g.sway else WIND)),
            " ".join(map(_n, g.uvs[i])),
        ]
        if "TexCoord1" in layout:
            parts.append(" ".join(map(_n, g.uvs2[i])) if g.uvs2 else "1 0")
        if tan:
            parts.append(" ".join(map(_n, tan[i])))
        rows.append("   ".join(parts))
    lo, hi = [[f(p[k] for p in g.positions) for k in range(3)] for f in (min, max)]
    bones = f"<BoneIDs>{', '.join(map(str, range(BONES)))}</BoneIDs>" if skinned else ""
    return (
        f'<Item><ShaderIndex value="{index}" />{_box("BoundingBoxMin", lo, lo[0])}{_box("BoundingBoxMax", hi, hi[0])}{bones}<VertexBuffer>'
        f'<Flags value="0" />'
        f'<Layout type="GTAV1">{"".join(f"<{x} />" for x in layout)}</Layout><Data>\n'
        + "\n".join(rows)
        + "\n</Data></VertexBuffer><IndexBuffer><Data>"
        + " ".join(map(str, g.triangles))
        + "</Data></IndexBuffer></Item>"
    )


def _box(tag: str, v, w=None) -> str:
    return f'<{tag} x="{_n(v[0])}" y="{_n(v[1])}" z="{_n(v[2])}"' + (f' w="{_n(w)}"' if w is not None else "") + " />"


def _parameters(shader: str, textures: dict, tuning: dict) -> str:
    out = []
    for name, value in PARAMETERS[shader]:
        if value is None:
            out.append(f'<Item name="{name}" type="Texture" />')
        elif isinstance(value, str):
            out.append(f'<Item name="{name}" type="Texture"><Name>{textures.get(value, value)}</Name></Item>')
        else:
            v = [*(value if name not in tuning else (tuning[name],)), 0, 0, 0][:4]
            out.append(f'<Item name="{name}" type="Vector" x="{_n(v[0])}" y="{_n(v[1])}" z="{_n(v[2])}" w="{_n(v[3])}" />')
    return "".join(out)


def xml(name: str, lods: dict, textures: dict, embedded: str, skeleton: str = "") -> str:
    """lods: "high" | "medium" | "low" -> [Geometry]; textures: diffuse, normal, specular -> texture name."""
    shaders, models, masks = [], [], {}
    for lod, geos in lods.items():
        items = []
        for g in geos:
            bad = set(g.tuning) - TUNED
            if g.material not in MATERIALS or bad:
                raise ForgeError(
                    f"unknown material {g.material!r}" if g.material not in MATERIALS else f"unknown shader number {sorted(bad)[0]!r}",
                    f"materials: {', '.join(MATERIALS)}; numbers: {', '.join(sorted(TUNED))}",
                )
            shader = (_shader(g.material, lod), tuple(sorted(g.tuning.items())))
            if shader not in shaders:
                shaders.append(shader)
            items.append(_geometry(g, shaders.index(shader), lod))
            masks[lod] = masks.get(lod, 0) | 1 << shader[0][2]
        skinned = geos[0].weights is not None
        models.append(
            f'<DrawableModels{LOD_TAGS[lod]}><Item><RenderMask value="255" /><Flags value="{int(skinned)}" /><HasSkin '
            f'value="{int(skinned)}" /><BoneIndex value="0" />'
            f'<Unknown1 value="{128 if skinned else 0}" /><Geometries>{"".join(items)}</Geometries></Item></DrawableModels{LOD_TAGS[lod]}>'
        )
    points = [p for geos in lods.values() for g in geos for p in g.positions]
    lo, hi = [[f(p[k] for p in points) for k in range(3)] for f in (min, max)]
    centre = [(a + b) / 2 for a, b in zip(lo, hi)]
    radius = max(math.dist(p, centre) for p in points)
    if any(g.weights is not None for geos in lods.values() for g in geos):
        # the game's own clothing keeps the box of the drawable one metre above its vertices: counted from the soles, not from the hip
        lo, hi, centre = [[v[0], v[1], v[2] + 1.0] for v in (lo, hi, centre)]
    items = "".join(
        f'<Item><Name>{s}</Name><FileName>{f}</FileName><RenderBucket value="{b}" /><Parameters>{_parameters(s, textures, dict(t))}'
        f"</Parameters></Item>"
        for (s, f, b), t in shaders
    )
    flags = "".join(
        f'<Flags{tag} value="{masks.get(lod, 0)}" />' for lod, tag in (("high", "High"), ("medium", "Med"), ("low", "Low"), ("verylow", "Vlow"))
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n<DrawableDictionary><Item><Name>{name}</Name>{_box("BoundingSphereCenter", centre)}'
        f'<BoundingSphereRadius value="{_n(radius)}" />{_box("BoundingBoxMin", lo)}{_box("BoundingBoxMax", hi)}'
        + "".join(f'<LodDist{x} value="9998" />' for x in ("High", "Med", "Low", "Vlow"))
        + flags
        + f"<ShaderGroup><TextureDictionary>{embedded}</TextureDictionary><Shaders>{items}</Shaders></ShaderGroup>{skeleton}{''.join(models)}<Lights "
        f"/></Item></DrawableDictionary>\n"
    )


def texture_names(name: str) -> dict:
    """'jbib_003_u' -> the names Rockstar gives its maps: jbib_diff_003_a_uni, jbib_normal_003, jbib_spec_003."""
    parts = name.split("_")
    number = next((i for i in range(len(parts) - 1, 0, -1) if parts[i].isdigit()), len(parts))
    slot, rest = "_".join(parts[:number]), "_".join(parts[number : number + 1]) or "000"
    suffix = {"u": "_uni", "r": "_whi"}.get(parts[-1], "")
    return {"diffuse": f"{slot}_diff_{rest}_a{suffix}", "normal": f"{slot}_normal_{rest}", "specular": f"{slot}_spec_{rest}"}


def flat(kind: str, name: str, folder: Path) -> Path:
    """The neutral map of an item. BC3, because BC1 makes every pixel with alpha 0 black: then nothing shines at all."""
    colour = FLAT[kind]
    if kind == "specular" and name.split("_")[0] in GRAIN:
        colour = (*colour[:3], 255)
    with tempfile.TemporaryDirectory(prefix="forge-flat-") as td:
        png = images.blank(4, 4, colour).save(Path(td) / f"flat_{kind}.png")
        return images.encode(png, folder, texture_names(name)[kind], "BC3" if kind == "specular" else "BC1", 4)


def write(name: str, lods: dict, maps: dict, out: Path, max_size: int = 1024, skeleton: str = "") -> dict:
    """maps: normal and specular images (optional). Missing maps become 4x4 neutral ones, as on Rockstar's flat items."""
    out, tex = Path(out), texture_names(name)
    with tempfile.TemporaryDirectory(prefix="forge-ydd-") as td:
        folder = Path(td) / name
        embedded = ""
        for kind in FLAT:
            own = maps.get(kind)
            shine = kind == "specular"
            dds = images.encode(own, folder, tex[kind], "BC3" if shine else "BC1", max_size, shine) if own else flat(kind, name, folder)
            embedded += images.texture_xml(tex[kind], dds, kind)
        src = Path(td) / f"{name}.ydd.xml"
        src.write_text(xml(name, lods, tex, embedded, skeleton), encoding="utf-8")
        got = rage.to_bin(src, out)
    if got.get("not_imported"):
        raise ForgeError(
            f"{out.name}: the converter dropped {got['not_imported'][:3]}", "report this: the forge wrote a field the format does not have"
        )
    return got

"""ydr models written as CodeWalker XML from plain meshes: shaders with their parameters, vertex layouts, tangents, LODs, lights, collision.

    d = Drawable("crate")
    d.mesh().polygon(points, uvs, Shader("normal_spec", {"DiffuseSampler": "crate_d"}))   # counter-clockwise from the visible side
    d.write(folder)                                                                       # crate.ydr.xml for rage.to_bin

UV v runs down, as in the game and in DDS files. In normal maps green points down the image (DirectX style). Colour 0 is light, not paint:
red = daylight ambient, green = artificial ambient, blue = the interior's extra ambient, alpha = opacity on alpha and decal shaders.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

from ..util import ForgeError, write_text
from . import bounds as collision
from . import geo
from .meta import num

WHITE = (255, 255, 255, 255)
INDOOR = (0, 115, 102, 255)   # the average of the game's own interiors
OUTDOOR = (255, 0, 0, 255)

_BASE = {"HardAlphaBlend": (1,), "useTessellation": (0,), "wetnessMultiplier": (1,)}
_ANIM = {"globalAnimUV1": (0, 1, 0), "globalAnimUV0": (1, 0, 0)}
_SPEC = {"specMapIntMask": (1, 0, 0), "specularIntensityMult": (1,), "specularFalloffMult": (100,), "specularFresnel": (0.75,)}
_TINT = {"matMaterialColorScale": (1, 0, 0, 1)}
_GLOW = {**_TINT, "HardAlphaBlend": (1,), "useTessellation": (0,)}
# family: (texture slots, parameters, vertex colour and uv only, or also a tangent), files: render bucket. From szio's Shaders.xml.
_FAMILIES = {
    "default": (("DiffuseSampler",), {**_TINT, **_BASE, **_ANIM}, False),
    "normal": (("DiffuseSampler", "BumpSampler"),
               {**_BASE, **_ANIM, "bumpiness": (1,), "specularIntensityMult": (0.125,), "specularFalloffMult": (100,),
                                                   "specularFresnel": (0.75,)}, True),
    "spec": (("DiffuseSampler", "SpecSampler"), {**_BASE, **_SPEC, "specularFresnel": (0.97,), **_ANIM}, False),
    "normal_spec": (("DiffuseSampler", "BumpSampler", "SpecSampler"), {**_BASE, "bumpiness": (1,), **_SPEC}, True),
    "emissive": (("DiffuseSampler",), {**_GLOW, "emissiveMultiplier": (1,), **_ANIM}, False),
    "emissivestrong": (("DiffuseSampler",), {**_GLOW, "emissiveMultiplier": (16,), **_ANIM}, False),
    "emissivenight": (("DiffuseSampler",), {**_GLOW, "emissiveMultiplier": (1,)}, False),
    "glass_env": (("DiffuseSampler", "BumpSampler", "SpecSampler"),
                  {"useTessellation": (0,), "bumpiness": (0.1,), **_SPEC, "specularFalloffMult": (400,),
                                                                     "specularFresnel": (0.96,), **_ANIM}, True),
    "cutout_fence": (("DiffuseSampler",), {"HardAlphaBlend": (0,), "useTessellation": (0,)}, False),
}
SHADERS = {
    "default": ("default", 0), "cutout": ("default", 3), "alpha": ("default", 1),
    "normal": ("normal", 0), "normal_cutout": ("normal", 3), "normal_alpha": ("normal", 1),
    "spec": ("spec", 0), "spec_alpha": ("spec", 1),
    "normal_spec": ("normal_spec", 0), "normal_spec_cutout": ("normal_spec", 3), "normal_spec_alpha": ("normal_spec", 1),
    "emissive": ("emissive", 0), "emissive_alpha": ("emissive", 1), "emissivestrong": ("emissivestrong", 0),
    "emissivestrong_alpha": ("emissivestrong", 1), "emissivenight": ("emissivenight", 0), "emissivenight_alpha": ("emissivenight", 1),
    "glass_env": ("glass_env", 1), "cutout_fence": ("cutout_fence", 3),
}
LODS = ("High", "Medium", "Low", "VeryLow")
_LOD_TAGS = {"High": "High", "Medium": "Med", "Low": "Low", "VeryLow": "Vlow"}
VERTEX_LIMIT = 65535


@dataclass(frozen=True)
class Shader:
    """`textures` maps sampler to texture name, `values` overrides parameters. Hashable, so equal shaders share one slot."""
    name: str
    textures: tuple = ()
    values: tuple = ()

    @classmethod
    def of(cls, name: str, textures: dict, values: dict | None = None) -> Shader:
        if name not in SHADERS:
            raise ForgeError(f"no shader {name} in the built-in table", "use one of " + ", ".join(SHADERS))
        family, params, _ = _FAMILIES[SHADERS[name][0]]
        missing = [s for s in family if s not in textures]
        if missing:
            raise ForgeError(f"shader {name} needs a texture for {', '.join(missing)}", "pass one, or pick a shader without that slot")
        for k in values or {}:
            if k not in params:
                raise ForgeError(f"shader {name} has no parameter {k}", "it has " + (", ".join(params) or "none"))
        return cls(name, tuple((s, textures[s]) for s in family), tuple(sorted((k, tuple(v)) for k, v in (values or {}).items())))

    @property
    def tangents(self) -> bool:
        return _FAMILIES[SHADERS[self.name][0]][2]

    def xml(self) -> str:
        family, bucket = SHADERS[self.name]
        params = {**_FAMILIES[family][1], **dict(self.values)}
        rows = [f'<Item name="{s}" type="Texture"><Name>{t}</Name></Item>' for s, t in self.textures]
        for k, v in params.items():
            x, y, z, w = (*v, 0, 0, 0)[:4]
            rows.append(f'<Item name="{k}" type="Vector" x="{num(x)}" y="{num(y)}" z="{num(z)}" w="{num(w)}"/>')
        # the shader is the family; cutout.sps, alpha.sps ... are only presets of it, and no shader of that name exists
        return (f'<Item><Name>{family}</Name><FileName>{self.name}.sps</FileName><RenderBucket value="{bucket}"/>\n<Parameters>'
                + "\n".join(rows) + "</Parameters></Item>\n")


class Mesh:
    """Triangles of one LOD, sorted into one geometry per shader."""

    def __init__(self):
        self.parts: dict[Shader, tuple[list, list, dict]] = {}
        self.looks: set = set()  # surfaces.Look of everything in it, for whoever makes the textures

    def vertex(self, shader: Shader, p, n, colour, uv) -> int:
        verts, _, seen = self.parts.setdefault(shader, ([], [], {}))
        key = (*(round(c, 5) for c in p), *(round(c, 3) for c in n), *colour, round(uv[0], 5), round(uv[1], 5))
        if key not in seen:
            seen[key] = len(verts)
            verts.append((tuple(p), tuple(n), tuple(colour), tuple(uv)))
        return seen[key]

    def triangle(self, shader: Shader, corners):
        """Three (position, normal, colour, uv)."""
        ids = [self.vertex(shader, *c) for c in corners]
        if len(set(ids)) == 3:
            self.parts[shader][1].append(tuple(ids))

    def polygon(self, points, uvs, shader: Shader, colours=None, normal=None):
        """A flat convex polygon with one normal."""
        n = normal or geo.unit(geo.normal(points))
        colours = colours or [INDOOR] * len(points)
        rows = [(p, n, c, uv) for p, c, uv in zip(points, colours, uvs)]
        for i in range(1, len(rows) - 1):
            if geo.length(geo.normal([rows[0][0], rows[i][0], rows[i + 1][0]])) > 1e-9:
                self.triangle(shader, (rows[0], rows[i], rows[i + 1]))

    @property
    def triangles(self) -> int:
        return sum(len(p[1]) for p in self.parts.values())

    @property
    def vertices(self) -> int:
        return sum(len(p[0]) for p in self.parts.values())

    def positions(self):
        return [v[0] for p in self.parts.values() for v in p[0]]


def tangents(verts, tris) -> list[tuple]:
    """(x, y, z, sign) per vertex. sign times cross(normal, tangent) points to the top of the texture."""
    tan = [[0.0, 0.0, 0.0] for _ in verts]
    up = [[0.0, 0.0, 0.0] for _ in verts]
    for t in tris:
        (p0, _, _, u0), (p1, _, _, u1), (p2, _, _, u2) = (verts[i] for i in t)
        e1, e2 = geo.sub(p1, p0), geo.sub(p2, p0)
        a, b, c, d = u1[0] - u0[0], -(u1[1] - u0[1]), u2[0] - u0[0], -(u2[1] - u0[1])
        det = a * d - c * b
        if abs(det) < 1e-14:
            continue
        r = 1 if det > 0 else -1  # weight by area, not by texel density
        for i in t:
            for k in range(3):
                tan[i][k] += (e1[k] * d - e2[k] * b) * r
                up[i][k] += (e2[k] * a - e1[k] * c) * r
    out = []
    for (_, n, _, _), t, u in zip(verts, tan, up):
        t = geo.sub(t, geo.scale(n, geo.dot(n, t)))
        if geo.length(t) < 1e-9:
            t = geo.cross(n, (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (0.0, 1.0, 0.0))
        t = geo.unit(t)
        out.append((*t, 1.0 if geo.dot(geo.cross(n, t), u) >= 0 else -1.0))
    return out


@dataclass
class Light:
    """A light that belongs to a model. `reach` is where it ends in metres; `cone` holds the inner and outer angle of a spot, measured
    from its axis (at most 90). The defaults are what the game's own ceiling lights use most."""
    position: tuple
    colour: tuple = (255, 214, 170)
    intensity: float = 10.0
    reach: float = 6.0
    kind: str = "Spot"
    direction: tuple = (0.0, 0.0, -1.0)
    cone: tuple = (30.0, 80.0)
    shadows: bool = False
    hours: int = 0xFFFFFF      # bit 0 = midnight to one
    flashiness: int = 0
    fade: int = 0              # metres from the camera at which it is switched off, 0 = by the game
    ceiling: tuple | None = None  # (normal, offset) of the plane behind which nothing is lit

    def xml(self) -> str:
        d = geo.unit(self.direction)
        t = geo.unit(geo.cross(d, (0.0, 0.0, 1.0) if abs(d[2]) < 0.9 else (0.0, 1.0, 0.0)))
        flags = (1 << 7 | 1 << 8 if self.shadows else 0) | (1 << 18 if self.ceiling else 0)
        n, o = self.ceiling or ((0.0, 0.0, 0.0), 0.0)

        def v(tag, value):
            return f"<{tag} value=\"{num(value)}\"/>"

        def xyz(tag, p, names="xyz"):
            return f"<{tag} " + " ".join(f'{a}="{num(c)}"' for a, c in zip(names, p)) + "/>"
        return ("<Item>" + xyz("Position", self.position) + xyz("Colour", self.colour,
                                                                "rgb") + v("Flashiness", self.flashiness) + v("Intensity", self.intensity)
                + v("Flags", flags) + v("BoneId", 0) + f"<Type>{self.kind}</Type>" + v("GroupId", 0)
                + v("TimeFlags", self.hours) + v("Falloff", self.reach)
                + v("FalloffExponent", 16 if self.kind == "Point" else 32) + xyz("CullingPlaneNormal", n) + v("CullingPlaneOffset", o)
                + "".join(v(x, y) for x, y in (("Unknown45", 0), ("Unknown46", 0), ("VolumeIntensity", 1), ("VolumeSizeScale", 1)))
                + xyz("VolumeOuterColour", (0, 0, 0), "rgb") + "".join(v(x, y) for x, y in (
                    ("LightHash", 0), ("VolumeOuterIntensity", 0), ("CoronaSize", 0), ("VolumeOuterExponent", 0), ("LightFadeDistance", self.fade),
                    ("ShadowBlur", 0),
                    ("ShadowFadeDistance", 15 if self.shadows else 0), ("SpecularFadeDistance", 0), ("VolumetricFadeDistance", 0),
                    ("ShadowNearClip", 0.01), ("CoronaIntensity", 1),
                    ("CoronaZBias", 0.1)))
                + xyz("Direction", d) + xyz("Tangent", t) + v("ConeInnerAngle", self.cone[0]) + v("ConeOuterAngle",
                                                                                                  self.cone[1]) + xyz("Extent", (1.0, 1.0, 1.0))
                + "<ProjectedTextureHash/></Item>\n")


@dataclass
class Texture:
    """A DDS file that lies in the folder named like the drawable (or the texture dictionary)."""
    name: str
    path: Path

    def xml(self) -> str:
        d = self.path.read_bytes()[:148]
        if d[:4] != b"DDS ":
            raise ForgeError(f"{self.path.name} is not a DDS file", "make it with rage.dds")
        height, width, mips = int.from_bytes(d[12:16], "little"), int.from_bytes(d[16:20], "little"), int.from_bytes(d[28:32], "little")
        fourcc = d[84:88]
        fmt = {b"DXT1": "D3DFMT_DXT1", b"DXT3": "D3DFMT_DXT3", b"DXT5": "D3DFMT_DXT5", b"ATI1": "D3DFMT_ATI1", b"ATI2": "D3DFMT_ATI2",
               b"BC4U": "D3DFMT_ATI1", b"BC5U": "D3DFMT_ATI2"}.get(fourcc)
        if fourcc == b"DX10":
            fmt = {71: "D3DFMT_DXT1", 72: "D3DFMT_DXT1", 74: "D3DFMT_DXT3", 77: "D3DFMT_DXT5", 78: "D3DFMT_DXT5", 80: "D3DFMT_ATI1",
                   83: "D3DFMT_ATI2",
                   98: "D3DFMT_BC7", 99: "D3DFMT_BC7"}.get(int.from_bytes(d[128:132], "little"))
        fmt = fmt or "D3DFMT_A8R8G8B8"
        return (f'<Item><Name>{self.name}</Name><Unk32 value="0"/><Usage>UNKNOWN</Usage><ExtraFlags value="0"/><Width value="{width}"/>'
                f'<Height value="{height}"/><MipLevels value="{max(mips, 1)}"/><Format>{fmt}</Format><FileName>{self.path.name}</FileName></Item>\n')


def dictionary_xml(textures) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n<TextureDictionary>\n' + "".join(t.xml() for t in textures) + "</TextureDictionary>\n"


@dataclass
class Drawable:
    name: str
    lods: dict = field(default_factory=dict)        # LODS name: Mesh
    distances: dict = field(default_factory=dict)   # LODS name: metres up to which that LOD is drawn
    textures: list = field(default_factory=list)    # embedded; leave empty when a ytd carries them
    lights: list = field(default_factory=list)
    collision: list = field(default_factory=list)   # parts of bounds.py, for props

    def mesh(self, lod: str = "High") -> Mesh:
        return self.lods.setdefault(lod, Mesh())

    def box(self):
        points = [p for m in self.lods.values() for p in m.positions()]
        if not points:
            raise ForgeError(f"{self.name} has no triangles", "give it geometry")
        lo, hi = geo.bounds(points)
        mid = geo.scale(geo.add(lo, hi), 0.5)
        return lo, hi, mid, max(geo.length(geo.sub(p, mid)) for p in points)

    def to_xml(self) -> str:
        lo, hi, mid, radius = self.box()
        shaders = list(dict.fromkeys(s for m in self.lods.values() for s in m.parts))

        def vec(tag, p):
            return f'<{tag} x="{num(p[0])}" y="{num(p[1])}" z="{num(p[2])}"/>\n'
        out = [f'<?xml version="1.0" encoding="UTF-8"?>\n<Drawable>\n<Name>{self.name}</Name>\n', vec("BoundingSphereCenter", mid),
               f'<BoundingSphereRadius value="{num(radius)}"/>\n', vec("BoundingBoxMin", lo), vec("BoundingBoxMax", hi)]
        out += [f'<LodDist{_LOD_TAGS[n]} value="{num(self.distances.get(n, 9998))}"/>\n' for n in LODS]
        for n in LODS:  # one bit for each render bucket the level uses, as in the game's own files
            used = {SHADERS[s.name][1] for s in self.lods[n].parts} if n in self.lods else ()
            out.append(f'<Flags{_LOD_TAGS[n]} value="{sum(1 << b for b in used)}"/>\n')
        out.append("<ShaderGroup>\n" + ("<TextureDictionary>\n" + "".join(t.xml() for t in self.textures) + "</TextureDictionary>\n" if self.textures
                                        else "")
                   + "<Shaders>\n" + "".join(s.xml() for s in shaders) + "</Shaders>\n</ShaderGroup>\n")
        for n in LODS:
            if n not in self.lods:
                continue
            out.append(f'<DrawableModels{n}>\n<Item>\n<RenderMask value="255"/>\n<Flags value="0"/>\n<HasSkin value="0"/>\n<BoneIndex value="0"/>\n'
                       '<Unknown1 value="0"/>\n<Geometries>\n')
            for s, (verts, tris, _) in self.lods[n].parts.items():
                out += [_geometry(shaders.index(s), s, v, t) for v, t in _split(verts, tris) if t]
            out.append(f"</Geometries>\n</Item>\n</DrawableModels{n}>\n")
        if self.lights:
            out.append("<Lights>\n" + "".join(x.xml() for x in self.lights) + "</Lights>\n")
        if self.collision:
            out.append(collision.to_xml(self.collision, embedded=True))
        return "".join(out) + "</Drawable>\n"

    def write(self, folder: Path) -> Path:
        path = Path(folder) / f"{self.name}.ydr.xml"
        write_text(path, self.to_xml())
        return path

    @property
    def report(self) -> dict:
        return {"triangles": {n: m.triangles for n, m in self.lods.items()}, "vertices": {n: m.vertices for n, m in self.lods.items()},
                "materials": len({s for m in self.lods.values() for s in m.parts})}


def _split(verts, tris):
    """Pieces that fit a 16-bit index."""
    if len(verts) <= VERTEX_LIMIT:
        return [(verts, tris)]
    out, ids, cur = [], {}, ([], [])
    for t in tris:
        if len(ids) + 3 > VERTEX_LIMIT:
            out.append(cur)
            ids, cur = {}, ([], [])
        for i in t:
            if i not in ids:
                ids[i] = len(cur[0])
                cur[0].append(verts[i])
        cur[1].append(tuple(ids[i] for i in t))
    return [*out, cur]


def _geometry(index: int, shader: Shader, verts, tris) -> str:
    lo, hi = geo.bounds(v[0] for v in verts)
    tan = tangents(verts, tris) if shader.tangents else None
    rows = []
    for i, (p, n, c, uv) in enumerate(verts):
        row = f"{p[0]:.6g} {p[1]:.6g} {p[2]:.6g}   {n[0]:.5g} {n[1]:.5g} {n[2]:.5g}   {c[0]} {c[1]} {c[2]} {c[3]}   {uv[0]:.6g} {uv[1]:.6g}"
        if tan:
            t = tan[i]
            row += f"   {t[0]:.5g} {t[1]:.5g} {t[2]:.5g} {t[3]:.0f}"
        rows.append(row)
    layout = "<Position/><Normal/><Colour0/><TexCoord0/>" + ("<Tangent/>" if tan else "")
    return (f'<Item><ShaderIndex value="{index}"/><BoundingBoxMin x="{num(lo[0])}" y="{num(lo[1])}" z="{num(lo[2])}"/>'
            f'<BoundingBoxMax x="{num(hi[0])}" y="{num(hi[1])}" z="{num(hi[2])}"/>\n<VertexBuffer><Flags value="0"/><Layout '
            f'type="GTAV1">{layout}</Layout><Data>\n'
            + "\n".join(rows) + "\n</Data></VertexBuffer>\n<IndexBuffer><Data>\n"
            + "\n".join(" ".join(f"{a} {b} {c}" for a, b, c in tris[i:i + 8]) for i in range(0, len(tris), 8)) + "\n</Data></IndexBuffer></Item>\n")


def sphere_of(lo, hi) -> tuple[tuple, float]:
    mid = geo.scale(geo.add(lo, hi), 0.5)
    return mid, math.dist(mid, hi)

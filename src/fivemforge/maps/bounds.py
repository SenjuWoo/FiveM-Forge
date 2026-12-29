"""Collision: ybn and the bounds inside a ydr, written as CodeWalker XML and read from XML or the game's binary.

Writing: collect Mesh and Box parts, then to_xml(parts). A map's ybn is a composite of GeometryBVH children. A prop's collision is
a composite of boxes, of convex Geometry when it moves, or of one GeometryBVH mesh when it never moves; that is how the game's own
props are built. An interior's materials carry the room index, which is how the game knows the room of whoever stands there.
"""
from __future__ import annotations

import math
import re
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from ..util import ForgeError, read_text
from . import geo
from .meta import inflate, is_xml, num

# common/data/materials/materials.dat: the position in the list is the id a ybn stores.
MATERIALS = """DEFAULT CONCRETE CONCRETE_POTHOLE CONCRETE_DUSTY TARMAC TARMAC_PAINTED TARMAC_POTHOLE RUMBLE_STRIP BREEZE_BLOCK ROCK ROCK_MOSSY STONE
COBBLESTONE BRICK MARBLE PAVING_SLAB SANDSTONE_SOLID SANDSTONE_BRITTLE SAND_LOOSE SAND_COMPACT SAND_WET SAND_TRACK SAND_UNDERWATER SAND_DRY_DEEP
SAND_WET_DEEP ICE ICE_TARMAC SNOW_LOOSE SNOW_COMPACT SNOW_DEEP SNOW_TARMAC GRAVEL_SMALL GRAVEL_LARGE GRAVEL_DEEP GRAVEL_TRAIN_TRACK DIRT_TRACK
MUD_HARD MUD_POTHOLE MUD_SOFT MUD_UNDERWATER MUD_DEEP MARSH MARSH_DEEP SOIL CLAY_HARD CLAY_SOFT GRASS_LONG GRASS GRASS_SHORT HAY BUSHES TWIGS LEAVES
WOODCHIPS TREE_BARK METAL_SOLID_SMALL METAL_SOLID_MEDIUM METAL_SOLID_LARGE METAL_HOLLOW_SMALL METAL_HOLLOW_MEDIUM METAL_HOLLOW_LARGE
METAL_CHAINLINK_SMALL METAL_CHAINLINK_LARGE METAL_CORRUGATED_IRON METAL_GRILLE METAL_RAILING METAL_DUCT METAL_GARAGE_DOOR METAL_MANHOLE
WOOD_SOLID_SMALL WOOD_SOLID_MEDIUM WOOD_SOLID_LARGE WOOD_SOLID_POLISHED WOOD_FLOOR_DUSTY WOOD_HOLLOW_SMALL WOOD_HOLLOW_MEDIUM WOOD_HOLLOW_LARGE
WOOD_CHIPBOARD WOOD_OLD_CREAKY WOOD_HIGH_DENSITY WOOD_LATTICE CERAMIC ROOF_TILE ROOF_FELT FIBREGLASS TARPAULIN PLASTIC PLASTIC_HOLLOW
PLASTIC_HIGH_DENSITY PLASTIC_CLEAR PLASTIC_HOLLOW_CLEAR PLASTIC_HIGH_DENSITY_CLEAR FIBREGLASS_HOLLOW RUBBER RUBBER_HOLLOW LINOLEUM LAMINATE
CARPET_SOLID CARPET_SOLID_DUSTY CARPET_FLOORBOARD CLOTH PLASTER_SOLID PLASTER_BRITTLE CARDBOARD_SHEET CARDBOARD_BOX PAPER FOAM FEATHER_PILLOW
POLYSTYRENE LEATHER TVSCREEN SLATTED_BLINDS GLASS_SHOOT_THROUGH GLASS_BULLETPROOF GLASS_OPAQUE PERSPEX CAR_METAL CAR_PLASTIC CAR_SOFTTOP
CAR_SOFTTOP_CLEAR CAR_GLASS_WEAK CAR_GLASS_MEDIUM CAR_GLASS_STRONG CAR_GLASS_BULLETPROOF CAR_GLASS_OPAQUE WATER BLOOD OIL PETROL FRESH_MEAT
DRIED_MEAT EMISSIVE_GLASS EMISSIVE_PLASTIC VFX_METAL_ELECTRIFIED VFX_METAL_WATER_TOWER VFX_METAL_STEAM VFX_METAL_FLAME PHYS_NO_FRICTION
PHYS_GOLF_BALL PHYS_TENNIS_BALL PHYS_CASTER PHYS_CASTER_RUSTY PHYS_CAR_VOID PHYS_PED_CAPSULE PHYS_ELECTRIC_FENCE PHYS_ELECTRIC_METAL
PHYS_BARBED_WIRE PHYS_POOLTABLE_SURFACE PHYS_POOLTABLE_CUSHION PHYS_POOLTABLE_BALL BUTTOCKS THIGH_LEFT SHIN_LEFT FOOT_LEFT THIGH_RIGHT SHIN_RIGHT
FOOT_RIGHT SPINE0 SPINE1 SPINE2 SPINE3 CLAVICLE_LEFT UPPER_ARM_LEFT LOWER_ARM_LEFT HAND_LEFT CLAVICLE_RIGHT UPPER_ARM_RIGHT LOWER_ARM_RIGHT
HAND_RIGHT NECK HEAD ANIMAL_DEFAULT CAR_ENGINE PUDDLE CONCRETE_PAVEMENT BRICK_PAVEMENT PHYS_DYNAMIC_COVER_BOUND VFX_WOOD_BEER_BARREL
WOOD_HIGH_FRICTION ROCK_NOINST BUSHES_NOINST METAL_SOLID_ROAD_SURFACE STUNT_RAMP_SURFACE""".split()

FLAG_NAMES = """UNKNOWN MAP_WEAPON MAP_DYNAMIC MAP_ANIMAL MAP_COVER MAP_VEHICLE VEHICLE_NOT_BVH VEHICLE_BVH VEHICLE_BOX PED RAGDOLL ANIMAL
ANIMAL_RAGDOLL OBJECT OBJECT_ENV_CLOTH PLANT PROJECTILE EXPLOSION PICKUP FOLIAGE FORKLIFT_FORKS TEST_WEAPON TEST_CAMERA TEST_AI TEST_SCRIPT
TEST_VEHICLE_WHEEL GLASS MAP_RIVER SMOKE UNSMASHED MAP_STAIRS MAP_DEEP_SURFACE""".split()
MATERIAL_FLAGS = """STAIRS NOT_CLIMBABLE SEE_THROUGH SHOOT_THROUGH NOT_COVER WALKABLE_PATH NO_CAM_COLLISION SHOOT_THROUGH_FX NO_DECAL NO_NAVMESH
NO_RAGDOLL VEHICLE_WHEEL NO_PTFX TOO_STEEP_FOR_PLAYER NO_NETWORK_SPAWN NO_CAM_COLLISION_ALLOW_CLIPPING""".split()

# (what it is, what collides with it), the pairs the game's own files use.
SOLID = (62, 133414592)          # walls, floors, furniture; complete without a hi@ file
STAIRS = (30, 133414464)         # the visible steps
STAIR_RAMP = (1 << 30, 65012224)  # the invisible slope feet and wheels follow
SHAPES = {0: "Sphere", 1: "Capsule", 3: "Box", 4: "Geometry", 8: "GeometryBVH", 10: "Composite", 12: "Disc", 13: "Cylinder", 15: "Cloth"}
VERTEX_LIMIT = 32767  # an index has 15 bits


def material_id(name: str) -> int:
    key = str(name).upper()
    if key in MATERIALS:
        return MATERIALS.index(key)
    from ..util import clip
    near = [m for m in MATERIALS if key.split("_")[0] in m]
    raise ForgeError(f"no surface material {name}",
                     f"close: {clip(', '.join(near), 300)}" if near else "e.g. CONCRETE, WOOD_SOLID_MEDIUM, CARPET_SOLID")


@dataclass(frozen=True)
class Surface:
    material: str = "DEFAULT"
    room: int = 0
    flags: tuple = ()  # names of MATERIAL_FLAGS

    @property
    def flag_text(self) -> str:
        return ", ".join("FLAG_" + f for f in self.flags) or "NONE"


@dataclass
class Mesh:
    """Triangles, counter-clockwise seen from the side that can be touched. `convex` writes the type a moving object needs."""
    flags: tuple = SOLID
    vertices: list = field(default_factory=list)
    triangles: list = field(default_factory=list)  # (a, b, c, surface index)
    surfaces: list = field(default_factory=list)
    convex: bool = False
    _seen: dict = field(default_factory=dict, repr=False)

    def vertex(self, p) -> int:
        key = (round(p[0], 4), round(p[1], 4), round(p[2], 4))
        if key not in self._seen:
            self._seen[key] = len(self.vertices)
            self.vertices.append(key)
        return self._seen[key]

    def polygon(self, points, surface: Surface):
        """A convex polygon, or the triangles of one."""
        if surface not in self.surfaces:
            self.surfaces.append(surface)
        m = self.surfaces.index(surface)
        ids = [self.vertex(p) for p in points]
        for i in range(1, len(ids) - 1):
            tri = (ids[0], ids[i], ids[i + 1])
            if len(set(tri)) == 3 and geo.length(geo.normal([self.vertices[v] for v in tri])) > 1e-7:
                self.triangles.append((*tri, m))


@dataclass
class Box:
    """A solid box, turned by a world rotation. The cheapest collision there is."""
    lo: tuple
    hi: tuple
    surface: Surface = Surface()
    flags: tuple = SOLID
    rotation: tuple = geo.IDENTITY


# ---- writing -------------------------------------------------------------------------------------------------------

def mass(vertices, triangles):
    """(volume, centre, inertia per kilogram) of a closed mesh, by summing signed tetrahedra; the box when it is not closed."""
    lo, hi = geo.bounds(vertices)
    size = geo.sub(hi, lo)
    mid = geo.scale(geo.add(lo, hi), 0.5)
    vol, c, sq = 0.0, [0.0] * 3, [0.0] * 3
    for t in triangles:
        a, b, d = (geo.sub(vertices[i], mid) for i in t[:3])
        v = geo.dot(a, geo.cross(b, d)) / 6
        vol += v
        for i in range(3):
            s = a[i] + b[i] + d[i]
            c[i] += v * s / 4
            sq[i] += v * (a[i] ** 2 + b[i] ** 2 + d[i] ** 2 + s * s) / 20
    box = max(size[0] * size[1] * size[2], 1e-6)
    if vol < box * 0.02:
        return box, mid, tuple((size[(i + 1) % 3] ** 2 + size[(i + 2) % 3] ** 2) / 12 for i in range(3))
    c = [x / vol for x in c]
    var = [max(sq[i] / vol - c[i] ** 2, 1e-6) for i in range(3)]
    return vol, geo.add(mid, c), (var[1] + var[2], var[0] + var[2], var[0] + var[1])


def _v(tag, v) -> str:
    return f'<{tag} x="{num(v[0])}" y="{num(v[1])}" z="{num(v[2])}"/>'


def _head(lo, hi, margin, volume, centre, inertia, surface: Surface | None = None) -> str:
    mid = geo.scale(geo.add(lo, hi), 0.5)
    s = surface or Surface()
    bits = sum(1 << MATERIAL_FLAGS.index(f) for f in s.flags)
    values = [("MaterialIndex", material_id(s.material)), ("MaterialColourIndex", 0), ("ProceduralID", 0), ("RoomID", s.room), ("PedDensity", 0),
              ("UnkFlags", bits & 255), ("PolyFlags", bits >> 8), ("UnkType", 1)]
    return (_v("BoxMin", lo) + _v("BoxMax", hi) + _v("BoxCenter", mid) + _v("SphereCenter", centre)
            + f'<SphereRadius value="{num(max(geo.length(geo.sub(p, centre)) for p in geo.corners(lo, hi)))}"/><Margin value="{num(margin)}"/>'
            + f'<Volume value="{num(volume)}"/>' + _v("Inertia", inertia) + "".join(f'<{n} value="{v}"/>' for n, v in values) + "\n")


def flag_text(value: int) -> str:
    return ", ".join(n for i, n in enumerate(FLAG_NAMES) if value >> i & 1) or "NONE"


def _placed(flags, q=geo.IDENTITY, at=(0.0, 0.0, 0.0)) -> str:
    rows = [(*geo.rotate(q, axis), 0.0) for axis in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))] + [(*at, 1.0)]
    text = "\n".join(" ".join(num(float(c)) for c in r) for r in rows)
    return (f"<CompositeTransform>{text}</CompositeTransform><CompositeFlags1>{flag_text(flags[0])}</CompositeFlags1>"
            f"<CompositeFlags2>{flag_text(flags[1])}</CompositeFlags2>\n")


def _mesh_xml(m: Mesh) -> tuple[str, tuple, tuple, tuple]:
    if len(m.vertices) > VERTEX_LIMIT:
        raise ForgeError(f"{len(m.vertices)} vertices in one collision mesh, the format ends at {VERTEX_LIMIT}", "split it or decimate the collision")
    lo, hi = geo.bounds(m.vertices)
    margin = 0.005 if m.convex else 0.04
    volume, centre, inertia = mass(m.vertices, m.triangles)
    lo, hi = geo.grow(lo, hi, margin)
    mid = tuple(round(c, 4) for c in geo.scale(geo.add(lo, hi), 0.5))
    rows = [f'<Item type="{"Geometry" if m.convex else "GeometryBVH"}">', _head(lo, hi, margin, volume, centre, inertia, m.surfaces[0]),
            _placed(m.flags),
            _v("GeometryCenter", mid), '<UnkFloat1 value="0"/><UnkFloat2 value="0"/>\n<Materials>']
    rows += [f'<Item><Type value="{material_id(s.material)}"/><ProceduralID value="0"/><RoomID value="{s.room}"/><PedDensity value="0"/>'
             f'<Flags>{s.flag_text}</Flags><MaterialColourIndex value="0"/><Unk value="0"/></Item>' for s in m.surfaces]
    rows.append("</Materials>\n<Vertices>" + "\n".join(", ".join(num(round(p[i] - mid[i], 5)) for i in range(3))
                                                       for p in m.vertices) + "</Vertices>\n<Polygons>")
    rows += [f'<Triangle m="{t[3]}" v1="{t[0]}" v2="{t[1]}" v3="{t[2]}" f1="0" f2="0" f3="0"/>' for t in m.triangles]
    return "\n".join(rows) + "</Polygons></Item>\n", lo, hi, (volume, centre, inertia)


def _box_xml(b: Box) -> tuple[str, tuple, tuple, tuple]:
    mid = geo.scale(geo.add(b.lo, b.hi), 0.5)
    half = geo.scale(geo.sub(b.hi, b.lo), 0.5)
    size = geo.scale(half, 2)
    volume = size[0] * size[1] * size[2]
    inertia = tuple((size[(i + 1) % 3] ** 2 + size[(i + 2) % 3] ** 2) / 12 for i in range(3))
    margin = max(0.002, min(0.04, min(half) / 8))
    head = _head(geo.scale(half, -1), half, margin, volume, (0.0, 0.0, 0.0), inertia, b.surface)
    text = f'<Item type="Box">{head}{_placed(b.flags, b.rotation, mid)}</Item>\n'
    lo, hi = geo.world_box(geo.scale(half, -1), half, mid, b.rotation)
    return text, lo, hi, (volume, mid, inertia)


def to_xml(parts, embedded: bool = False) -> str:
    """BoundsFile XML for a .ybn, or the <Bounds> element to put into a drawable."""
    parts = [p for p in parts if isinstance(p, Box) or p.triangles]
    if not parts:
        raise ForgeError("no collision to write", "every solid surface needs collision, or players fall through it")
    done = [_box_xml(p) if isinstance(p, Box) else _mesh_xml(p) for p in parts]
    lo, hi = geo.bounds([d[1] for d in done] + [d[2] for d in done])
    total = sum(d[3][0] for d in done)
    centre = tuple(sum(d[3][0] * d[3][1][i] for d in done) / total for i in range(3))
    inertia = [0.0, 0.0, 0.0]
    for volume, c, own in (d[3] for d in done):
        o = geo.sub(c, centre)
        for i in range(3):
            inertia[i] += volume / total * (own[i] + o[(i + 1) % 3] ** 2 + o[(i + 2) % 3] ** 2)
    body = f'<Bounds type="Composite">{_head(lo, hi, 0.0, total, centre, inertia)}<Children>\n{"".join(d[0] for d in done)}</Children></Bounds>'
    return body if embedded else f'<?xml version="1.0" encoding="UTF-8"?>\n<BoundsFile>{body}</BoundsFile>\n'


# ---- reading -------------------------------------------------------------------------------------------------------

@dataclass
class Part:
    """One leaf of a bounds tree, in the space of the file."""
    kind: str
    lo: tuple
    hi: tuple
    flags: tuple = (0, 0)
    vertices: list = field(default_factory=list)
    triangles: list = field(default_factory=list)  # (a, b, c, surface index), primitives as their boxes
    surfaces: list = field(default_factory=list)
    polygons: int = 0
    points: int = 0


def _bits(value: int) -> tuple:
    return tuple(n for i, n in enumerate(MATERIAL_FLAGS) if value >> i & 1)


def _surface(d1: int, d2: int) -> Surface:
    t = d1 & 255
    return Surface(MATERIALS[t] if t < len(MATERIALS) else f"MATERIAL_{t}", d1 >> 16 & 31, _bits(d1 >> 24 | (d2 & 255) << 8))


_BOX_FACES = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))


def _add_box(part: Part, points, surface: int):
    base = len(part.vertices)
    part.vertices += points
    for a, b, c, d in _BOX_FACES:
        part.triangles += [(base + a, base + b, base + c, surface), (base + a, base + c, base + d, surface)]


def _polygon_box(p) -> list:
    """The eight corners of a box polygon, which stores the four corners no two of which share an edge."""
    a, b, c, d = p
    mid = geo.scale(geo.add(geo.add(a, b), geo.add(c, d)), 0.25)
    if geo.dot(geo.sub(b, a), geo.cross(geo.sub(c, a), geo.sub(d, a))) < 0:
        b, c = c, b
    far = [geo.sub(geo.scale(mid, 2), q) for q in (a, b, c, d)]
    return [a, far[3], far[2], b, far[1], c, d, far[0]]


class _Reader:
    def __init__(self, data: bytes, detail: bool = True):
        self.s, self.detail = inflate(data)[1], detail

    def tree(self, o: int, flags, rows, out: list, depth: int = 0):
        s, u = self.s, struct.unpack_from
        kind = SHAPES.get(s[o + 0x10], f"type {s[o + 0x10]}")
        hi, lo = u("<3f", s, o + 0x20), u("<3f", s, o + 0x30)

        def place(p):
            return p if rows is None else tuple(sum(p[r] * rows[r][i] for r in range(3)) + rows[3][i] for i in range(3))
        if kind == "Composite":
            count = u("<H", s, o + 0xA0)[0]
            kids, trans, fl = (u("<Q", s, o + x)[0] & 0xFFFFFFF for x in (0x70, 0x78, 0x90))
            for i in range(count):
                child = u("<Q", s, kids + 8 * i)[0] & 0xFFFFFFF
                if not child or depth > 4:
                    continue
                m = [u("<3f", s, trans + 64 * i + 16 * r) for r in range(4)] if trans else None
                if m and rows:
                    m = [tuple(sum(m[r][k] * rows[k][c] for k in range(3)) + (rows[3][c] if r == 3 else 0) for c in range(3)) for r in range(4)]
                self.tree(child, u("<II", s, fl + 8 * i) if fl else (0, 0), m or rows, out, depth + 1)
            return
        part = Part(kind, *geo.bounds(place(p) for p in geo.corners(lo, hi)), tuple(flags))
        out.append(part)
        if kind not in ("Geometry", "GeometryBVH"):
            part.surfaces = [_surface(u("<I", s, o + 0x4C)[0], s[o + 0x5C])]
            _add_box(part, [place(p) for p in geo.corners(lo, hi)], 0)
            part.polygons = 1
            return
        polys, verts, mats, index = (u("<Q", s, o + x)[0] & 0xFFFFFFF for x in (0x88, 0xB0, 0xF0, 0x118))
        q, c = u("<3f", s, o + 0x90), u("<3f", s, o + 0xA0)
        nv, np = u("<II", s, o + 0xD0)
        part.points, part.polygons = nv, np
        part.surfaces = [_surface(*u("<II", s, mats + 8 * i)) for i in range(s[o + 0x120])] if mats else []
        if not self.detail:
            return
        raw = u(f"<{nv * 3}h", s, verts)
        part.vertices = [place((raw[i] * q[0] + c[0], raw[i + 1] * q[1] + c[1], raw[i + 2] * q[2] + c[2])) for i in range(0, nv * 3, 3)]
        for i in range(np):
            at = polys + 16 * i
            t = s[at] & 7
            m = s[index + i] if index else 0
            if t == 0:
                a, b, d = u("<3H", s, at + 4)
                part.triangles.append((a & 0x7FFF, b & 0x7FFF, d & 0x7FFF, m))
            elif t == 3:
                _add_box(part, _polygon_box([part.vertices[k] for k in u("<4h", s, at + 4)]), m)
            else:
                ends = [u("<H", s, at + 2)[0]] if t == 1 else u("<HH", s, at + 2)[:1] + u("<H", s, at + 8)
                r = u("<f", s, at + 4)[0]
                _add_box(part, geo.corners(*geo.grow(*geo.bounds(part.vertices[k] for k in ends if k < nv), r)), m)


def _floats(text: str) -> list[float]:
    return [float(x) for x in re.findall(r"[-+0-9.eE]+", text or "")]


def _vec(e, tag):
    c = e.find(tag)
    return tuple(float(c.get(a, 0)) for a in "xyz") if c is not None else (0.0, 0.0, 0.0)


def _val(e, tag) -> int:
    c = e.find(tag)
    return int(float(c.get("value", 0))) if c is not None else 0


def _flag_value(text: str, problems: list) -> int:
    v = 0
    for n in re.split(r"[,\s]+", (text or "").strip()):
        if n in FLAG_NAMES:
            v |= 1 << FLAG_NAMES.index(n)
        elif n and n != "NONE":
            problems.append(f"{n} is not a collision flag; the converter drops the whole list and nothing collides")
    return v


def _from_xml(e, flags, rows, out, problems):
    kind = e.get("type", "")
    if kind == "Composite":
        for k in e.findall("Children/Item"):
            t = _floats(k.findtext("CompositeTransform"))
            m = [tuple(t[i:i + 3]) for i in (0, 4, 8, 12)] if len(t) == 16 else None
            _from_xml(k, (_flag_value(k.findtext("CompositeFlags1"), problems), _flag_value(k.findtext("CompositeFlags2"), problems)), m, out,
                      problems)
        return

    def place(p):
        return p if rows is None else tuple(sum(p[r] * rows[r][i] for r in range(3)) + rows[3][i] for i in range(3))
    lo, hi = _vec(e, "BoxMin"), _vec(e, "BoxMax")
    part = Part(kind, *geo.bounds(place(p) for p in geo.corners(lo, hi)), flags)
    out.append(part)
    if kind not in ("Geometry", "GeometryBVH"):
        i = _val(e, "MaterialIndex")
        part.surfaces = [Surface(MATERIALS[i] if i < len(MATERIALS) else str(i), _val(e, "RoomID"))]
        _add_box(part, [place(p) for p in geo.corners(lo, hi)], 0)
        part.polygons = 1
        return
    c = _vec(e, "GeometryCenter")
    f = _floats(e.findtext("Vertices"))
    part.vertices = [place((f[i] + c[0], f[i + 1] + c[1], f[i + 2] + c[2])) for i in range(0, len(f) - 2, 3)]
    for m in e.findall("Materials/Item"):
        t = _val(m, "Type")
        names = tuple(n[5:] for n in re.split(r"[,\s]+", m.findtext("Flags") or "") if n.startswith("FLAG_"))
        part.surfaces.append(Surface(MATERIALS[t] if t < len(MATERIALS) else str(t), _val(m, "RoomID"), names))
    n = part.points = len(part.vertices)
    for p in e.find("Polygons") if e.find("Polygons") is not None else ():
        part.polygons += 1
        g = {k: v for k, v in p.attrib.items()}
        m = int(g.get("m", 0))
        ids = [int(g[k]) for k in ("v1", "v2", "v3", "v4", "v") if k in g]
        if any(i >= n for i in ids):
            problems.append(f"a {p.tag} uses vertex {max(ids)} of {n}")
        elif p.tag == "Triangle":
            part.triangles.append((*ids[:3], m))
        elif p.tag == "Box" and len(ids) == 4:
            _add_box(part, _polygon_box([part.vertices[i] for i in ids]), m)
        elif ids:
            _add_box(part, geo.corners(*geo.grow(*geo.bounds(part.vertices[i] for i in ids), float(g.get("radius", 0)))), m)


def load(path, detail: bool = True) -> dict:
    """{"parts": [Part], "lo", "hi", "problems": [text]}. Without detail the triangles of a binary file are only counted."""
    path = Path(path)
    data = path.read_bytes()
    parts: list[Part] = []
    problems: list[str] = []
    try:
        if is_xml(data):
            root = ET.fromstring(read_text(path).lstrip("\ufeff \r\n\t"))
            top = root if root.tag == "Bounds" else root.find("Bounds")
            if top is None:
                raise ForgeError(f"{path.name}: <{root.tag}> holds no <Bounds>", "expected the CodeWalker XML of a .ybn")
            if root.tag == "BoundsFile" and top.get("type") != "Composite":
                problems.append(f"the root is a {top.get('type')}; the game expects a Composite")
            _from_xml(top, (0, 0), None, parts, problems)
        else:
            r = _Reader(data, detail)
            if SHAPES.get(r.s[0x10]) != "Composite":
                problems.append(f"the root is a {SHAPES.get(r.s[0x10], 'unknown type')}; the game expects a Composite")
            r.tree(0, (0, 0), None, parts)
    except ForgeError as e:
        raise ForgeError(e.args[0] if path.name in str(e) else f"{path.name}: {e}", e.fix) from e
    except (struct.error, IndexError, ValueError, OverflowError, ET.ParseError) as e:
        raise ForgeError(f"{path.name}: damaged collision file: {e}", "export it again") from e
    lo, hi = geo.bounds([p.lo for p in parts] + [p.hi for p in parts]) if parts else ((0, 0, 0), (0, 0, 0))
    return {"parts": parts, "lo": lo, "hi": hi, "problems": problems}


def slope(points) -> float:
    """Angle of a surface against the horizontal in degrees, 0 for a floor, 180 for a ceiling."""
    n = geo.normal(points)
    size = geo.length(n)
    return math.degrees(math.acos(max(-1.0, min(1.0, n[2] / size)))) if size > 1e-12 else 90.0

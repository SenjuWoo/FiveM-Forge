"""Texture liveries: give a car's paint a livery layer, add pictures to it, draw the template to paint on.

    add_layer([main.yft, hi.yft], "mycar_sign_1")     # paint1 or paint2 becomes paint3, in place, read back
    template(yft, "mycar_livery.png")                 # the outline of every painted panel where the picture has it

How the game does it (measured on the police car and the ambulance): the paint material vehicle_paint3 reads the mud from the first UV map and the
livery from the second. The material names <anything>_sign_1; SetVehicleLivery(car, n) shows <anything>_sign_<n + 1> of the car's own .ytd.

The layer made here is unfolded like a parcel, front to the left on the driver's side, nothing mirrored: driver's side, passenger side, top, and
below them front and rear. The same picture fits every car that gets its layer this way as long as the proportions are close.
"""

from __future__ import annotations

import copy
import math
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import rage
from ..clothing import images
from ..util import ForgeError, write_text
from . import model

PLAIN = ("vehicle_paint1", "vehicle_paint2")
GREY = re.compile(r"|vehicle_generic_.*")  # a body texture that only carries gloss; anything else is a picture that must keep its UV map
MARGIN = 0.01
ROWS = {"Position": 3, "Normal": 3, "Colour0": 4, "Colour1": 4, "BlendWeights": 4, "BlendIndices": 4, "Tangent": 4}
REGIONS = ("driver_side", "passenger_side", "top", "front", "rear")


class Mesh:
    """The vertices of one geometry as columns."""

    def __init__(self, node):
        self.node = node
        self.shader = int(node.find("ShaderIndex").get("value"))
        self.layout = [c.tag for c in node.find("VertexBuffer/Layout")]
        at, self.at = 0, {}
        for c in self.layout:
            self.at[c] = at
            at += ROWS.get(c, 2)
        self.rows = [line.split() for line in (node.findtext("VertexBuffer/Data") or "").splitlines() if line.strip()]
        self.index = [int(x) for x in (node.findtext("IndexBuffer/Data") or "").split()]

    def vec(self, i: int, column: str, n: int = 3) -> list[float]:
        a = self.at[column]
        return [float(x) for x in self.rows[i][a : a + n]]

    def write(self) -> None:
        def line(r):
            return "   ".join(" ".join(r[self.at[c] : self.at[c] + ROWS.get(c, 2)]) for c in self.layout)

        pad = "\n       "
        self.node.find("VertexBuffer/Data").text = pad + pad.join(map(line, self.rows)) + "\n      "
        self.node.find("IndexBuffer/Data").text = (
            pad + pad.join(" ".join(map(str, self.index[i : i + 24])) for i in range(0, len(self.index), 24)) + "\n      "
        )


def _meshes(root) -> list[Mesh]:
    dr = root.find("Drawable")
    return [
        Mesh(g) for lod in model.LODS for g in (dr.find(lod).iter("Item") if dr.find(lod) is not None else ()) if g.find("ShaderIndex") is not None
    ]


def _shaders(root) -> list:
    return list(root.find("Drawable/ShaderGroup/Shaders"))


def _texture(shader, sampler: str) -> str:
    p = next((p for p in shader.find("Parameters") if p.get("name") == sampler), None)
    return (p.findtext("Name") or "").lower() if p is not None else ""


def _body(shader) -> bool:
    """Primary or secondary colour: bonnets and roofs are often the secondary."""
    p = next((p for p in shader.find("Parameters") if p.get("name") == "matDiffuseColor"), None)
    return p is not None and round(float(p.get("x", 0))) == 2 and round(float(p.get("y", 0))) in (1, 2)


# ---- the unfolded car ------------------------------------------------------------------------------------------------


class Parcel:
    """Where a point of the car lies in the picture. Coordinates: x right, y front, z up; v counts from the top of the picture."""

    def __init__(self, low, high):
        self.low, self.high = low, high
        w, l, h = (b - a for a, b in zip(low, high))
        self.scale = max(l / (1 - 2 * MARGIN), 2 * w / (1 - 3 * MARGIN), (3 * h + w) / (1 - 5 * MARGIN))
        side, top = h / self.scale, w / self.scale
        self.rows = {"driver_side": MARGIN, "passenger_side": 2 * MARGIN + side, "top": 3 * MARGIN + 2 * side, "ends": 4 * MARGIN + 2 * side + top}

    def face(self, p, n) -> str:
        """Which picture a triangle belongs to, from its centre and its normal."""
        ax, ay, az = map(abs, n)
        if n[2] > 0 and az >= 0.9 * max(ax, ay):
            return "top"
        reach = (p[1] - (self.low[1] + self.high[1]) / 2) / (self.high[1] - self.low[1])
        if ay > ax and abs(reach) > 0.38:
            return "front" if reach > 0 else "rear"
        return "driver_side" if p[0] < (self.low[0] + self.high[0]) / 2 else "passenger_side"

    def at(self, face: str, p) -> tuple[float, float]:
        (x0, y0, _), (x1, y1, z1), s = self.low, self.high, self.scale
        if face == "top":
            return MARGIN + (y1 - p[1]) / s, self.rows["top"] + (x1 - p[0]) / s
        down = (z1 - p[2]) / s
        if face == "driver_side":
            return MARGIN + (y1 - p[1]) / s, self.rows[face] + down
        if face == "passenger_side":
            return MARGIN + (p[1] - y0) / s, self.rows[face] + down
        if face == "front":
            return MARGIN + (x1 - p[0]) / s, self.rows["ends"] + down
        return 2 * MARGIN + (x1 - x0) / s + (p[0] - x0) / s, self.rows["ends"] + down

    def pixels(self, size: int) -> dict[str, list[int]]:
        """{side: [left, top, right, bottom]}"""
        out = {}
        for face in REGIONS:
            a, b = self.at(face, self.low), self.at(face, self.high)
            out[face] = [round(size * v) for v in (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))]
        return out


AXES = {"driver_side": (-1, 0, 0), "passenger_side": (1, 0, 0), "top": (0, 0, 1), "front": (0, 1, 0), "rear": (0, -1, 0)}


def _faces(m: Mesh, box: Parcel) -> list[str]:
    """The picture of every triangle. Where a rounded corner could belong to two of them the neighbours decide, else the edge between
    front and side runs in a zigzag and the stripes of a livery break there."""
    near = [_triangle(m, t) for t in range(0, len(m.index) - 2, 3)]
    spot = [tuple(round(x, 4) for x in m.vec(i, "Position")) for i in range(len(m.rows))]  # hard edges have double vertices
    edges: dict[tuple, list[int]] = {}
    for t in range(len(near)):
        a, b, c = (spot[v] for v in m.index[3 * t : 3 * t + 3])
        for e in ((a, b), (b, c), (c, a)):
            edges.setdefault((min(e), max(e)), []).append(t)
    beside: list[list[tuple[int, float]]] = [[] for _ in near]
    for (a, b), users in edges.items():
        for t in users if len(users) == 2 else ():
            beside[t].append((users[users[0] == t], math.dist(a, b)))
    way = [[x / (math.hypot(*n) or 1) for x in n] for _, n in near]
    for _ in range(4):  # small bumps do not decide; a hard edge stays one
        way = [_mean(n, [(way[o], d) for o, d in beside[t]]) for t, n in enumerate(way)]
    out = [box.face(p, n) for (p, _), n in zip(near, way)]
    for _ in range(12):
        moved = 0
        for t, n in enumerate(way):
            around = {out[o] for o, _ in beside[t]} - {out[t]}
            if not around:
                continue
            long = sum(d for _, d in beside[t]) or 1

            def worth(face, t=t, n=n, long=long):
                facing = sum(a * b for a, b in zip(AXES[face], n))
                return facing + 0.6 * sum(d for o, d in beside[t] if out[o] == face) / long - (9 if facing < 0.3 else 0)

            best = max(sorted(around), key=worth)
            if worth(best) > worth(out[t]) + 1e-6:
                out[t], moved = best, moved + 1
        if not moved:
            break
    return out


def _mean(n, others) -> list[float]:
    long = sum(d for _, d in others) or 1
    out = list(n)
    for o, d in others:
        like = max(0.0, sum(a * b for a, b in zip(n, o)) - 0.5) * 2 * d / long
        out = [a + like * b for a, b in zip(out, o)]
    size = math.hypot(*out) or 1
    return [x / size for x in out]


def _triangle(m: Mesh, i: int) -> tuple[list[float], list[float]]:
    ids = m.index[i : i + 3]
    p, n = [m.vec(v, "Position") for v in ids], [m.vec(v, "Normal") for v in ids]
    return [sum(x) / 3 for x in zip(*p)], [sum(x) for x in zip(*n)]


def _bounds(meshes) -> tuple[list[float], list[float]]:
    points = [m.vec(i, "Position") for m in meshes for i in range(len(m.rows))]
    return [min(c) for c in zip(*points)], [max(c) for c in zip(*points)]


def _unfold(m: Mesh, box: Parcel) -> None:
    """The mud map moves to the first UV map, the parcel becomes the second. Vertices on an edge of the parcel are doubled."""
    dirt = m.at.get("TexCoord1", m.at["TexCoord0"])
    first, fresh = m.at["TexCoord0"], "TexCoord1" not in m.at
    rows, known, index = [], {}, []
    for t, face in zip(range(0, len(m.index) - 2, 3), _faces(m, box)):
        for v in m.index[t : t + 3]:
            key = v, face
            if key not in known:
                r, uv = list(m.rows[v]), [f"{x:.6g}" for x in box.at(face, m.vec(v, "Position"))]
                mud = r[dirt : dirt + 2]
                if fresh:
                    r[first : first + 2] = [*mud, *uv]
                else:
                    r[first : first + 2], r[dirt : dirt + 2] = mud, uv
                known[key] = len(rows)
                rows.append(r)
            index.append(known[key])
    if len(rows) > 65535:
        raise ForgeError(
            f"one mesh of the car has {len(rows)} vertices with a livery layer; the game takes 65535", "split the body mesh, or reduce it"
        )
    if fresh:
        layout = m.node.find("VertexBuffer/Layout")
        layout.insert(m.layout.index("TexCoord0") + 1, ET.Element("TexCoord1"))
        m.layout.insert(m.layout.index("TexCoord0") + 1, "TexCoord1")
        m.at = {c: a + (2 if a > first else 0) for c, a in m.at.items()} | {"TexCoord1": first + 2}
    m.rows, m.index = rows, index
    m.write()


def _repaint(shader, texture: str) -> None:
    """vehicle_paint1 or vehicle_paint2 -> vehicle_paint3: the same values plus the three of the livery, in the order the game's cars have."""
    params = shader.find("Parameters")
    shader.find("Name").text, shader.find("FileName").text = "vehicle_paint3", "vehicle_paint3.sps"
    by = {p.get("name"): p for p in params}
    sign = copy.deepcopy(by["DiffuseSampler"])
    sign.set("name", "DiffuseSampler2")
    sign.find("Name").text = texture
    if by.get("SpecSampler") is not None and by["SpecSampler"].find("Name") is not None:
        by["SpecSampler"].find("Name").text = "vehicle_generic_smallspecmap"  # the silver flakes need the tiled map that is gone now
    order = list(params)

    def put(name: str, item) -> None:
        order.insert(order.index(by[name]) + (name != "matDiffuseColor") if name in by else len(order), item)

    put("DamageSampler" if "DamageSampler" in by else "DiffuseSampler", sign)
    put("envEffThickness", ET.Element("Item", {"name": "diffuse2SpecMod", "type": "Vector", "x": "0.8", "y": "0", "z": "0", "w": "0"}))
    put("matDiffuseColor", ET.Element("Item", {"name": "matDiffuseColor2", "type": "Vector", "x": "1", "y": "1", "z": "1", "w": "1"}))
    params[:] = order


def add_layer(files: list[Path], texture: str) -> dict:
    """Give the body paint of these files (a .yft and its _hi) a livery layer that shows `texture`. The files change only when both convert."""
    with tempfile.TemporaryDirectory(prefix="forge-livery-") as t:
        td, roots, parts = Path(t), [], []
        for f, plain in zip(files, rage.legacy_copies(files, td / "gen8")):
            rage.to_xml(plain, td / f"{f.name}.xml", tex=td / "tex")
            root = ET.parse(td / f"{f.name}.xml").getroot()
            shaders = _shaders(root)
            picked = {i for i, s in enumerate(shaders) if s.findtext("Name") in PLAIN and _body(s)}
            printed = {i for i in picked if not GREY.fullmatch(_texture(shaders[i], "DiffuseSampler"))}
            if not picked - printed:
                names = sorted({s.findtext("Name") for s in shaders if "paint" in s.findtext("Name")})
                raise ForgeError(
                    f"{f.name}: no paint that can take a livery"
                    + (f": its colours are in the texture {_texture(shaders[min(printed)], 'DiffuseSampler')}" if printed else ""),
                    "paint the design into that texture: fivemforge texture extract <ytd>, then texture set"
                    if printed
                    else "the body has to use vehicle_paint1 or vehicle_paint2 with the primary or secondary colour; "
                    f"it has {', '.join(names) or 'no paint material'}",
                )
            mine = [m for m in _meshes(root) if m.shader in picked - printed]
            roots.append((f, root, shaders, picked - printed))
            parts.append(mine)
        box = Parcel(*_bounds(parts[0]))
        before = {}
        for (f, root, shaders, picked), mine in zip(roots, parts):
            before[f] = sum(len(m.index) // 3 for m in mine)
            for m in mine:
                _unfold(m, box)
            for i in picked:
                _repaint(shaders[i], texture)
            write_text(td / f"{f.name}.xml", '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, "unicode"))
            lost = rage.to_bin(td / f"{f.name}.xml", td / "out" / f.name, tex=td / "tex").get("not_imported")
            rage.like(f, td / "out" / f.name)
            back = model.read(td / "out" / f.name)
            old = model.read(f)
            if (
                lost
                or model.liveries(back, None)["sampler"] != texture
                or {k: v["triangles"] for k, v in back.lods.items()} != {k: v["triangles"] for k, v in old.lods.items()}
                or list(back.bones) != list(old.bones)
                or len(back.children) != len(old.children)
            ):
                raise ForgeError(f"{f.name}: the livery layer did not survive the conversion", "report it: a forge bug", code=3)
        for f, *_ in roots:
            f.write_bytes((td / "out" / f.name).read_bytes())
    return {"files": [f.name for f in files], "triangles_painted": sum(before.values())}


# ---- the template ---------------------------------------------------------------------------------------------------------


def template(yft: Path, target: Path, size: int = 2048) -> dict:
    """Draw the livery map of a car: white where a panel is, lines where its triangles meet. For a layer made by the forge the answer says
    where each side of the car lies, in pixels."""
    with tempfile.TemporaryDirectory(prefix="forge-livery-") as t:
        rage.to_xml(yft, Path(t) / "m.yft.xml", tex=Path(t) / "tex")
        root = ET.parse(Path(t) / "m.yft.xml").getroot()
    signs = {i for i, s in enumerate(_shaders(root)) if re.search(r"_sign_\d+$", _texture(s, "DiffuseSampler2"))}
    mine = [m for m in _meshes(root) if m.shader in signs and "TexCoord1" in m.at]
    if not mine:
        raise ForgeError(f"{yft.name} has no livery layer", "add a livery first: fivemforge vehicle livery <resource> <image>")
    img, box, level = images.blank(size, size, (70, 74, 80, 255)), Parcel(*_bounds(mine)), set(root.find("Drawable/DrawableModelsHigh").iter("Item"))
    shapes, ours = [], 0
    for m in [m for m in mine if m.node in level]:
        for t, face in zip(range(0, len(m.index) - 2, 3), _faces(m, box)):
            uv = [m.vec(v, "TexCoord1", 2) for v in m.index[t : t + 3]]
            shapes.append([(u * size, v * size) for u, v in uv])
            want = box.at(face, m.vec(m.index[t], "Position"))
            ours += abs(want[0] - uv[0][0]) + abs(want[1] - uv[0][1]) < 0.002
    for s in shapes:
        _fill(img, s)
    for s in shapes:
        for a, b in zip(s, s[1:] + s[:1]):
            _line(img, a, b)
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    img.save(target)
    return {"template": str(target), "size": size, "panels": len(shapes), **({"sides": box.pixels(size)} if ours > 0.95 * len(shapes) else {})}


def _fill(img, s) -> None:
    ys = [p[1] for p in s]
    for y in range(max(0, int(min(ys))), min(img.height - 1, int(max(ys))) + 1):
        xs = []
        for (ax, ay), (bx, by) in zip(s, s[1:] + s[:1]):
            if ay != by and min(ay, by) <= y + 0.5 <= max(ay, by):
                xs.append(ax + (bx - ax) * (y + 0.5 - ay) / (by - ay))
        if len(xs) > 1:
            a, b = max(0, round(min(xs))), min(img.width, round(max(xs)) + 1)
            if b > a:
                i = (y * img.width + a) * 4
                img.data[i : i + (b - a) * 4] = b"\xff\xff\xff\xff" * (b - a)


def _line(img, a, b) -> None:
    n = max(1, int(max(abs(b[0] - a[0]), abs(b[1] - a[1]))))
    for i in range(min(n, 4 * img.width) + 1):
        x, y = int(a[0] + (b[0] - a[0]) * i / n), int(a[1] + (b[1] - a[1]) * i / n)
        if 0 <= x < img.width and 0 <= y < img.height:
            k = (y * img.width + x) * 4
            img.data[k : k + 4] = b"\x5a\x78\xb4\xff"

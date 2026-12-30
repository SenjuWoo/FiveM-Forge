"""asset change: a model bigger, wider, thicker, turned, moved, or without one of its parts, by numbers instead of a 3D program.

A change of the whole model takes everything along: every level, the skeleton, the collision, the lights and the parts of a breakable
prop. A change of one part (--only) leaves the rest alone.
"""
from __future__ import annotations

import math
import shutil
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .. import reload
from ..clothing import skeleton as freemode
from ..maps.meta import num
from ..util import ForgeError
from . import glb, quoted
from .export import diffuse
from .mesh import Model, Surface, _set, _value, _vector

HOW = {"scale": "1.2, or 1.5,1,1 for wide, deep, high", "size-m": "0.6,0.6,1.1 in metres (0 keeps a side)", "move": "0,0,0.05 in metres"}


def numbers(text, word: str, count: tuple = (1, 3)) -> list[float]:
    try:
        out = [float(x) for x in str(text).replace(";", ",").replace("x", ",").split(",") if x.strip()]
    except ValueError:
        out = []
    if len(out) not in count or not all(math.isfinite(v) for v in out):
        raise ForgeError(f"--{word} {text!r} is not {' or '.join(map(str, count))} numbers", f"for example --{word} {HOW[word]}")
    return out


def plan(box, scale=None, size=None, move=None, turn: float = 0.0, mirror: bool = False) -> tuple[list, tuple]:
    """-> (matrix, scale per axis)"""
    s = [1.0, 1.0, 1.0]
    if scale:
        v = numbers(scale, "scale")
        s = v * 3 if len(v) == 1 else v
    if size:
        want = numbers(size, "size-m")
        have = [b - a for a, b in zip(*box)]
        if len(want) == 1:  # one number: the longest side
            s = [want[0] / max(have)] * 3
        else:
            s = [w / h if w and h > 1e-6 else 1.0 for w, h in zip(want, have)]
    if not all(0.01 <= v <= 100 for v in s):
        raise ForgeError(f"a scale of {', '.join(f'{v:.3g}' for v in s)} is out of range", "0.01 to 100; --mirror turns left into right")
    if mirror:
        s[0] = -s[0]
    t = numbers(move, "move", (3,)) if move else (0, 0, 0)
    half = math.radians(turn) / 2
    return glb.matrix(t, (0, 0, math.sin(half), math.cos(half)), s), tuple(s)


def moved(s: Surface, m: list, grow: float = 0.0) -> Surface:
    """The surface after the matrix. `grow`: metres outwards along the normals."""
    turned = glb.turn_normal(m)
    s.source = list(range(len(s)))
    points = s.points
    if grow:
        out: dict = {}  # corners at one place go the same way, or the surface tears at its seams
        for p, n in zip(points, s.normals):
            key = tuple(round(v, 4) for v in p)
            out[key] = tuple(a + b for a, b in zip(out.get(key, (0, 0, 0)), n))
        ways = [out[tuple(round(v, 4) for v in p)] for p in points]
        points = [tuple(a + b * grow / (math.hypot(*w) or 1.0) for a, b in zip(p, w)) for p, w in zip(points, ways)]
    s.points, s.normals = [glb.apply(m, p) for p in points], [turned(n) for n in s.normals]
    if glb.determinant(m) < 0:
        t = s.triangles
        s.triangles = [c for i in range(0, len(t), 3) for c in (t[i], t[i + 2], t[i + 1])]
    return s


# ---- skeleton, collision, lights -----------------------------------------------------------------------------------------------------

def _corners(lo, hi) -> list:
    return [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]


def _rows(e: ET.Element, wide: int) -> list:
    v = [float(x) for x in (e.text or "").split()]
    return [v[i:i + wide] for i in range(0, len(v), wide)]


def _write(e: ET.Element, rows, between: str = " ") -> None:
    e.text = "\n" + "\n".join(between.join(num(v) for v in r) for r in rows) + "\n"


def _only_turn(c: list) -> list:
    return [*c[:12], 0.0, 0.0, 0.0, 1.0]


def _turned_back(c: list) -> list:
    return [c[0], c[4], c[8], 0.0, c[1], c[5], c[9], 0.0, c[2], c[6], c[10], 0.0, 0.0, 0.0, 0.0, 1.0]


def _turn_of(m: list, s: tuple) -> tuple:
    angle = math.atan2(m[1] / s[0], m[0] / s[0])
    return 0.0, 0.0, math.sin(angle / 2), math.cos(angle / 2)


def bounds(e: ET.Element, m: list, s: tuple) -> list[str]:
    """Collision after the matrix. Children keep their own turn; the change of size goes into their shape."""
    if e.get("type") != "Composite":
        shape(e, m, s)
        return []
    notes = set()
    for child in e.findall("Children/Item"):
        at = child.find("CompositeTransform")
        rows = _rows(at, 4)
        c = [*rows[0][:3], 0.0, *rows[1][:3], 0.0, *rows[2][:3], 0.0, *rows[3][:3], 1.0]
        size = glb.matrix((0, 0, 0), glb.IDENTITY, tuple(map(abs, s)))
        local = glb.times(glb.times(_turned_back(c), size), _only_turn(c))
        inside = (local[0], local[5], local[10])
        if max(abs(local[i]) for i in (1, 2, 4, 6, 8, 9)) > 0.02 * max(inside):
            notes.add(f"a {child.get('type')} of the collision lies at an angle: it keeps its right angles, so it fits a little less well")
        new = glb.times(glb.matrix((0, 0, 0), _turn_of(m, s)), _only_turn(c))
        new[12:15] = glb.apply(m, c[12:15])
        shape(child, glb.matrix((0, 0, 0), glb.IDENTITY, inside), inside)
        _write(at, [(*new[i * 4:i * 4 + 3], rows[i][3]) for i in range(4)])
    _boxes(e, m, s)
    return sorted(notes)


def _boxes(e: ET.Element, m: list, s: tuple) -> None:
    lo, hi = freemode.bounds([glb.apply(m, p) for p in _corners(_vector(e, "BoxMin"), _vector(e, "BoxMax"))])
    _set(e, "BoxMin", lo)
    _set(e, "BoxMax", hi)
    for tag in ("BoxCenter", "SphereCenter"):
        _set(e, tag, glb.apply(m, _vector(e, tag)))
    _set(e, "SphereRadius", (_value(e, "SphereRadius") * max(map(abs, s)),), ("value",))
    _set(e, "Volume", (_value(e, "Volume") * abs(s[0] * s[1] * s[2]),), ("value",))


def shape(e: ET.Element, m: list, s: tuple) -> None:
    """One box, cylinder, capsule or mesh of a collision."""
    _boxes(e, m, s)
    v = _vector(e, "Inertia")
    if v != (1.0, 1.0, 1.0):
        _set(e, "Inertia", [x * max(map(abs, s)) ** 2 for x in v])
    old = _vector(e, "GeometryCenter")
    new = glb.apply(m, old)
    _set(e, "GeometryCenter", new)
    for tag in ("Vertices", "Vertices2"):
        rows = e.find(tag)
        if rows is None or not (rows.text or "").strip():
            continue
        points = [[float(x) for x in line.split(",")] for line in rows.text.strip().split("\n")]
        _write(rows, [[a - b for a, b in zip(glb.apply(m, [x + y for x, y in zip(p, old)]), new)] for p in points], ", ")
    middle, flipped = abs(s[0] * s[1] * s[2]) ** (1 / 3), glb.determinant(m) < 0
    for p in e.findall("Polygons/*"):
        if p.get("radius"):
            p.set("radius", num(float(p.get("radius")) * middle))
        if flipped and p.tag == "Triangle":
            for a, b in (("v2", "v3"), ("f1", "f3")):
                x, y = p.get(a), p.get(b)
                if x is not None and y is not None:
                    p.set(a, y)
                    p.set(b, x)


def bones(e: ET.Element, m: list, s: tuple) -> None:
    """The places of the bones; their turns stay. The root carries what the whole model was turned or moved by."""
    turn = _turn_of(m, s)
    for b in e.findall("Skeleton/Bones/Item"):
        t = _vector(b, "Translation")
        if int(_value(b, "ParentIndex", -1)) < 0:
            _set(b, "Translation", glb.apply(m, t))
            if abs(turn[2]) > 1e-9:
                _set(b, "Rotation", freemode.chain(turn, _vector(b, "Rotation", "xyzw")), "xyzw")
        else:
            _set(b, "Translation", [a * k for a, k in zip(t, s)])


def lights(root: ET.Element, m: list) -> None:
    turned = glb.turn_normal(m)
    for light in root.findall("Lights/Item"):
        _set(light, "Position", glb.apply(m, _vector(light, "Position")))
        for tag in ("Direction", "Tangent"):
            if any(_vector(light, tag)):
                _set(light, tag, turned(_vector(light, tag)))


def fragment(root: ET.Element, m: list, s: tuple) -> list[str]:
    """The physics of a prop that breaks."""
    notes = []
    _set(root, "BoundingSphereCenter", glb.apply(m, _vector(root, "BoundingSphereCenter")))
    _set(root, "BoundingSphereRadius", (_value(root, "BoundingSphereRadius") * max(map(abs, s)),), ("value",))
    for item in root.findall("BoneTransforms/Item"):
        rows = _rows(item, 4)
        _write(item, [(*r[:3], x) for r, x in zip(rows, glb.apply(m, [r[3] for r in rows]))])
    for lod in root.findall("Physics/*"):
        old = _vector(lod, "PositionOffset")
        new = glb.apply(m, old)
        for tag in ("PositionOffset", "Unknown40"):
            _set(lod, tag, new)
        for item in lod.findall("Transforms/Item"):  # places of the parts, counted from the centre of mass
            rows = _rows(item, 4)
            at = glb.apply(m, [a + b for a, b in zip(rows[3], old)])
            rows[3][:3] = [a - b for a, b in zip(at, new)]
            _write(item, rows)
        for item in lod.findall("Children/Item/Drawable/Matrix"):  # the place of a part's collision, counted from its bone
            rows = _rows(item, 3)
            rows[3] = [a * k for a, k in zip(rows[3], s)]
            _write(item, rows)
        for box in lod.findall("Archetype/Bounds"):
            notes += bounds(box, m, s)
    return notes


# ---- the command ------------------------------------------------------------------------------------------------------------------------

def parts(model: Model) -> list[tuple]:
    """[(group, shader number, words that name it)]"""
    out = []
    for g in model.groups.values():
        table = model.shaders(g.drawable)
        for number in g.shaders():
            words = {g.name.lower(), g.name.lower().replace(f".{g.level}", ""), g.name.lower().rpartition(".")[2], str(number),
                     table[number]["name"].lower(), (diffuse(table[number]) or "").lower()}
            out.append((g, number, words - {"", g.level}))
    return out


def pick(model: Model, words) -> list[tuple]:
    every = parts(model)
    out = []
    for word in words:
        w = word.lower().strip()
        hits = [p for p in every if w in p[2]] or [p for p in every if len(w) > 2 and any(w in x for x in p[2])]
        if not hits:
            names = sorted({diffuse(model.shaders(g.drawable)[n]) or model.shaders(g.drawable)[n]["name"] for g, n, _ in every})
            things = sorted({g.name.rpartition(".")[2] for g, _, _ in every} - {"high", "medium", "low", "verylow"})
            raise ForgeError(f"no part {word!r}", f"by texture: {', '.join(names[:12])}" + (f"; by bone: {', '.join(things[:12])}" if things else ""))
        out += [h for h in hits if h not in out]
    return out


def change(path, out, scale=None, size=None, move=None, turn: float = 0.0, mirror: bool = False, grow: float = 0.0, only=(), remove=(),
           force: bool = False) -> dict:
    path = Path(path).resolve()
    shaped = bool(scale or size or move or turn or mirror or grow)
    if not shaped and not remove:
        raise ForgeError("nothing to change", "say what: --scale 1.2, --size-m 0.6,0.6,1, --move 0,0,0.1, --turn 90, --grow 2 (millimetres), --mirror, "
                         "--remove <part>; with --only <part> it is for that part alone", next=f"fivemforge asset info {quoted(path)}")
    if not math.isfinite(turn) or not -100 <= grow <= 100:
        raise ForgeError(f"--grow {grow} is out of range" if math.isfinite(turn) else "--turn is not a number", "--grow takes millimetres, -100 to 100")
    if not out:
        raise ForgeError("say where the new file goes", "--out <file or folder>; the old file stays unless you name it and add --force")
    out = Path(out).resolve()
    out = out if out.suffix.lower() == path.suffix.lower() else out / path.name
    if out.exists() and not force:
        raise ForgeError(f"{out} exists already", "--force replaces it, another --out writes elsewhere")
    with tempfile.TemporaryDirectory(prefix="forge-change-") as td:
        work = Path(td)
        model = Model.open(path, work)
        before, tris = model.box(), model.triangles()
        done, notes = [], []
        for g, number, _ in pick(model, remove):
            done.append(f"removed {g.name}: {diffuse(model.shaders(g.drawable)[number]) or number}")
            model.put(g, number, None)
        if all(not g.geometries for g in model.groups.values()):
            raise ForgeError("that would remove all of it", "leave a part")
        for g in [g for g in model.groups.values() if not g.geometries]:
            model.drop_group(g)
        if shaped:
            text, more = _shape(model, only, grow, dict(scale=scale, size=size, move=move, turn=turn, mirror=mirror))
            done.append(text)
            notes += more
        model.refit()
        made = work / "done" / out.name
        made.parent.mkdir()
        model.save(made, path)
        again = Model.open(made, work / "again")
        if again.triangles() != model.triangles():
            raise ForgeError(f"{out.name}: other triangles were read back than were written", "report it: a forge bug", code=3)
        after, now = again.box(), again.triangles()
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made, out)
    if path.suffix.lower() != ".ydd" and max(abs(a - b) for x, y in zip(before, after) for a, b in zip(x, y)) > 0.02:
        notes.append(f'its size changed: tell the ytyp with map edit, {{"do": "fit", "model": "{path.stem.lower()}"}}, or it vanishes at the edge of the screen')
    if only and shaped and (far := [k for k in now if k not in {g.level for g, *_ in pick(model, only)}]):
        notes.append(f"{', '.join(far)}: this part is no part of its own there, so from far away it looks as before")
    if (only or remove) and (model.root.find("Bounds") is not None or model.root.tag == "Fragment"):
        notes.append("the collision is the old one")
    return {"ok": True, "file": str(out), "done": done, "size_m": {"before": _size(before), "now": _size(after)},
            "triangles": tris if tris == now else {"before": tris, "now": now}, **({"notes": notes} if notes else {}),
            "checked": "read back: triangles and size", "not_tested": "loading in the game", **reload.note_of(out),
            "next": f"fivemforge asset view {quoted(out)}"}


def _size(box) -> list:
    return [round(b - a, 3) for a, b in zip(*box)]


def _shape(model: Model, only, grow: float, how: dict) -> tuple[str, list]:
    chosen, notes = pick(model, only) if only else parts(model), []
    first = {next(iter(model.triangles()))}
    points = [p for g, n, _ in chosen if g.level in first or len(chosen) == 1 for p in g.surface(n).points] if only else []
    box = freemode.bounds(points) if points else model.box()
    m, s = plan(box, **how)
    if only:  # a part turns and grows around its own middle
        c = [(a + b) / 2 for a, b in zip(*box)]
        m = glb.times(glb.times(glb.matrix(m[12:15]), glb.matrix(c)), glb.times(_only_turn(m), glb.matrix([-v for v in c])))
    if model.clothing() and not only and (how["turn"] or how["mirror"] or how["move"]) and any(g.skinned for g in model.groups.values()):
        notes.append("the body stays where it is: look at the garment on it, clothing check <pack>")
    new = [(g, n, moved(g.surface(n), m, grow / 1000)) for g, n, _ in chosen]  # read before the bones move
    if not only:
        notes += _whole(model, m, s)
    for g, n, surface in new:
        model.put(g, n, surface)
    words = [f"{len(new)} parts"]
    if s != (1.0, 1.0, 1.0):
        words.append(f"scaled {', '.join(f'{v:.3g}' for v in s)}")
    if how["move"]:
        words.append(f"moved {how['move']}")
    if how["turn"]:
        words.append(f"turned {how['turn']:g} degrees")
    if grow:
        words.append(f"{grow:g} mm thicker")
    return ", ".join(words), notes


def _whole(model: Model, m: list, s: tuple) -> list[str]:
    """Everything that is not a triangle."""
    for d in model.drawables:
        bones(d, m, s)
    notes = fragment(model.root, m, s) if model.root.tag == "Fragment" else []
    if (box := model.root.find("Bounds")) is not None:
        notes += bounds(box, m, s)
    lights(model.root, m)
    model.replace_places()
    return notes

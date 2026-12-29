"""map occluders: what tells the game not to draw something, at a place or around an interior.

    clear((100.0, -200.0, 30.0))                              # which occluders stand there
    clear("resources/abc_bar", "resources/abc_bar_clear")      # the maps of the game without those that meet the interior

An occluder is an unseen block: what lies behind it is not drawn. One that stands in a new interior makes walls and furniture vanish while
somebody turns the camera.
"""
from __future__ import annotations

from pathlib import Path

from .. import place, vanilla
from ..util import ForgeError
from . import carve, check, geo, merge, meta, occluders, view
from .package import Out, clean_name
from .site import _every


def volumes(e: dict, a: dict, spare: float = 0.3) -> list[carve.Volume]:
    """The rooms of an interior, given with the entity that places it, as blocks in the world, `spare` metres smaller on every side."""
    out = []
    for r in a["rooms"][1:]:
        lo, hi = tuple(c + spare for c in r["bbMin"]), tuple(c - spare for c in r["bbMax"])
        if all(b - c > 0.2 for b, c in zip(hi, lo)):
            out.append(block(lo, hi, e["position"], geo.world(e["rotation"], mlo=True), r["name"]))
    return out


def rooms(found: dict) -> list[carve.Volume]:
    """The rooms of every interior a resource places."""
    inside, out = {meta.name_hash(a["name"]): a for a in view.interiors(found)}, []
    for f in found.get("ymap", {}).values():
        for e in meta.load(f)["entities"]:
            a = inside.get(meta.name_hash(e["archetypeName"])) if e["_type"] == "CMloInstanceDef" else None
            out += volumes(e, a) if a else []
    return out


def block(lo, hi, position, turn, name: str = "") -> carve.Volume:
    """A box that stands somewhere, turned."""
    planes = []
    for k in range(3):
        axis = tuple(float(i == k) for i in range(3))
        for n, d in ((axis, hi[k]), (geo.scale(axis, -1), -lo[k])):
            w = geo.rotate(turn, n)
            planes.append(carve.Plane(w, d + geo.dot(w, position)))
    return carve.Volume(planes, name)


def meeting(blocks: list, skip=()) -> dict[str, Path]:
    """{ymap: file} of the maps of the game whose occluders stand in one of the blocks."""
    if not blocks:
        return {}
    lo, hi = geo.bounds(p for v in blocks for p in v.box())
    names = [n for n in _every("ymap", lo, hi) if n not in skip]
    return {n: p for n, p in place.extract("ymap", names).items() if any(occluders.found(meta.load(p), blocks))}


def clear(source, out=None, *, radius: float | None = None, name: str | None = None, keep_xml=None, force: bool = False) -> dict:
    if not vanilla.ready():
        raise ForgeError("this needs the index of your game", "about a minute, once; the game is only read", next="fivemforge vanilla index")
    own: dict[str, Path] = {}  # a map the resource streams itself is what the game sees, not the one of the game
    if isinstance(source, Path):
        files = check.files(source)
        blocks, own = rooms(files), files.get("ymap", {})
        if not blocks:
            raise ForgeError(f"no interior is placed by {source}", "a resource with a .ytyp and the .ymap that ends in _milo_, or a place: x y z")
        about = {"rooms": len(blocks)}
    else:
        if len(source) != 3:
            raise ForgeError(f"{len(source)} numbers are no place", "x y z in metres", next="fivemforge map occluders 465.2 -1879.4 26")
        (x, y, z), r = source, radius or 5.0
        blocks = [carve.Frame((x, y, z), 0.0).block(-r, r, -r, r, -0.5, 4.0)]
        about = {"around": [x, y, z], "radius": r}
    found = meeting(blocks, skip=own) | {n: p for n, p in own.items() if any(occluders.found(meta.load(p), blocks))}
    rows = []
    for n, p in found.items():
        m = meta.load(p)
        boxes, shapes = occluders.found(m, blocks)
        every = occluders.listing(m)
        rows += [{"ymap": n, **every[i]} for i in boxes] + [{"ymap": n, **every[len(m["boxOccluders"]) + i]} for i in shapes]
    result = {**about, "found": len(rows), "occluders": rows[:20]}
    if not rows:
        return {**result, "says": "no occluder stands there: something else hides it (portal, room box, detail distance): fivemforge data interior-problems"}
    if yours := sorted(f"{n}.ymap" for n in found if n in own):
        result["yours"] = f"{', '.join(yours)} is part of your resource: put the new file in its place, or two resources stream the same map"
    if out is None:
        return result
    pack = Out(out, clean_name(name or Path(out).resolve().name), "legacy", keep_xml, force)
    changed = {}
    for n, p in found.items():
        m = merge.read(p)
        changed[n] = occluders.clear(m, blocks)
        pack.add(f"{n}.ymap", meta.to_xml(m))
    done = pack.write()
    left = [n for n in found if any(occluders.found(meta.load(Path(done["resource"]) / "stream" / f"{n}.ymap"), [_smaller(v) for v in blocks]))]
    return {**result, "changed": changed, "resource": done["resource"], "files": done["files"], **({"wrong": f"still in the way: {', '.join(left)}"} if left else {})}


def _smaller(v: carve.Volume, by: float = 0.03) -> carve.Volume:
    return carve.Volume([carve.Plane(p.normal, p.distance - by) for p in v], v.name)

"""The lot of a house that goes: takes it out of everything (holes.Cutter.pull), closes the ground, and reads back that both came true.

    changed = clear(cutter, pack, site, house)
    proof(site, house, pack.root)                  # {what was tested: "ok" or what is wrong}

`map place --replace` puts something else there, `map cut --house` leaves it empty.
"""
from __future__ import annotations

from pathlib import Path

from . import drawn, geo
from .holes import Cutter, Written, loose
from .pull import CELL, House, earthen, plot
from .rays import Tree
from .site import DOWN, Site, skin


def clear(cutter: Cutter, pack, site: Site, house: House, floor: float | None = None, rooms: list = ()) -> dict:
    """`rooms` are blocks in which the new ground stays below `floor`."""
    changed = cutter.pull(site, house)
    for (i, k), z in house.ground.items():
        x, y = (i + 0.5) * CELL, (k + 0.5) * CELL
        if any(lo[0] - CELL <= x <= hi[0] + CELL and lo[1] - CELL <= y <= hi[1] + CELL for lo, hi in (v.box() for v in rooms)):
            house.ground[i, k] = min(z, floor)
    seen = Tree((t, 0) for p in site.pieces if not p.gone for t, opaque in site.surfaces(p) if opaque and site.here(t) and not house.holds(t))
    solid = [Tree((t, 0) for t in skin(f) if not house.holds(t)) for n, f in site.collision.items() if "@" not in n]

    def standing(x, y, z):
        found = [min((hit.distance for tree in trees if (hit := tree.first((x, y, z), DOWN, 4.0))), default=None) for trees in ([seen], solid)]
        return None if None in found else z - max(found)
    made = plot(house, house.bare(standing), pack, cutter.archetypes)
    return {**changed, **({"new_ground_m2": made} if made else {})}


def new_ground(house: House, root: Path) -> list[tuple]:
    """The triangles of the ground that was made for the lot, in the world; what is seen of it is also what carries."""
    made = [drawn.load(f) for f in (root / "stream").glob("*_plot.ydr")]
    return [tuple(geo.add(house.middle, p) for p in t) for d in made for t, _ in d.surfaces()]


def proof(site: Site, house: House, root: Path) -> dict:
    """Is it gone, near by and for the feet, and is there ground where it stood?"""
    w = Written(site, root / "stream")

    def size(rows) -> float:
        return sum(geo.length(geo.normal(t)) / 2 for t in rows if house.holds(t))
    stays = {p.model for p in site.pieces if loose(p) or earthen(p.model)}
    left = size(t for t, model in w.surfaces() if model not in stays)
    hard = size(t for n, f in site.collision.items() if "@" not in n for t in skin(w.own.get(f"{n}.ybn", f)))
    ground = Tree([*((t, 0) for t, _ in w.surfaces() if site.here(t)), *((t, 0) for t in new_ground(house, root))])
    bare = len(house.bare(lambda x, y, z: z - hit.distance if (hit := ground.first((x, y, z), DOWN, 4.0)) else None)) * CELL * CELL
    return {"old_house_gone": f"{left:.0f} square metres of it are still seen" if left > 2 else "ok",
            "old_house_not_solid": f"{hard:.0f} square metres of it are still solid" if hard > 2 else "ok",
            "ground_where_it_stood": f"none on {bare:.0f} square metres" if bare > 2 else "ok"}

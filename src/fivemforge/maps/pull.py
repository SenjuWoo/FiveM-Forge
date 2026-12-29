"""One house taken out of the city, near by and from afar.

    house = House(site, blocks, floor)           # the house that stands in these blocks: which spots of the ground it covers
    house.holds(corners)                          # was this triangle a part of it?
    plot(house, "abc_plot")                       # ground for the spots where nothing is left to stand on

The game has no houses, only models, and one model is often a whole row of them, or a house together with its yard. So a house is found by
what is seen: everything higher than a fence that hangs together, seen from above. The same question then sorts the triangles of every
model, of the far models and of the collision; paving, yards and neighbours stay.
"""
from __future__ import annotations

import math
from functools import cached_property

from .. import place
from ..util import ForgeError
from . import bounds, build, carve, drawable, geo, meta, places, shell, surfaces
from .site import DOWN, Piece, Site

CELL = 0.5
FENCE = 2.2       # metres: what is lower does not hold two houses together
EAVES = 2         # cells round the house that go with it: steps, gutters, things on the wall
LARGEST = 45.0    # metres: more is no single house
KERB = 0.2        # metres over the ground that are still ground
GROUND = {"rd", "road", "land", "lnd", "ground", "grnd", "gnd", "terrain", "grass", "water", "tree", "hedge", "cliff", "rock", "hill", "beach", "sand", "canyon", "coast"}
AROUND = [(i, k) for i in (-1, 0, 1) for k in (-1, 0, 1) if i or k]


def cell(x: float, y: float) -> tuple[int, int]:
    return math.floor(x / CELL), math.floor(y / CELL)


def earthen(model: str) -> bool:
    """A piece of ground, a street or something that grows, by the words in its name?"""
    return bool({w.strip("0123456789") for w in model.lower().split("_")} & GROUND)


def _spots(t, above: float):
    """The cells under a triangle, as far as it is higher than `above`."""
    n = max(1, math.ceil(max(math.dist(t[i][:2], t[i - 1][:2]) for i in range(3)) / (CELL * 0.8)))
    up = max(1, math.ceil(max(abs(t[i][2] - t[i - 1][2]) for i in range(3)) / 1.0)) if n == 1 else n
    n = max(n, up)
    for i in range(n + 1):
        for k in range(n + 1 - i):
            a, b = i / n, k / n
            c = 1 - a - b
            if a * t[0][2] + b * t[1][2] + c * t[2][2] > above:
                yield cell(a * t[0][0] + b * t[1][0] + c * t[2][0], a * t[0][1] + b * t[1][1] + c * t[2][1])


class NoHouse(ForgeError):
    """Nothing there is as high as a house."""


class House:
    def __init__(self, site: Site, blocks: list[carve.Volume], floor: float):
        self.site, self.floor = site, floor
        covered = {c for p in site.pieces if not earthen(p.model) and place.house(p.model, "prop", [b - a for a, b in zip(*p.box)])
                   for t, _ in site.surfaces(p) if site.here(t) for c in _spots(t, floor + FENCE)}
        boxes = [v.box() for v in blocks]
        todo = [c for c in covered if any(lo[0] <= (c[0] + 0.5) * CELL <= hi[0] and lo[1] <= (c[1] + 0.5) * CELL <= hi[1] for lo, hi in boxes)]
        core = set(todo)
        while todo:
            i, k = todo.pop()
            for c in ((i + a, k + b) for a, b in AROUND):
                if c in covered and c not in core:
                    core.add(c)
                    todo.append(c)
        if not core:
            raise NoHouse("no house stands there, only things lower than a fence", "map open, map place and map cut take such things away where they are in the way")
        self.core, self.cells = core, set(core)
        for _ in range(EAVES):
            self.cells |= {c for i, k in self.cells for a, b in AROUND if (c := (i + a, k + b)) not in covered}
        lo, hi = self.span
        self.size = tuple(round(b - a, 1) for a, b in zip(lo, hi))
        if max(self.size) > LARGEST:
            raise ForgeError(f"what stands there is one building of {self.size[0]:g} x {self.size[1]:g} m", "too large to be taken away as one house. Choose: 1. another "
                             "place. 2. an interior behind its wall: map open", next=f"fivemforge map open {' '.join(f'{c:g}' for c in site.at)}")

    @property
    def span(self) -> tuple[tuple, tuple]:
        """Its lowest and highest corner on the ground."""
        return tuple(min(c[i] for c in self.cells) * CELL for i in (0, 1)), tuple((max(c[i] for c in self.cells) + 1) * CELL for i in (0, 1))

    @property
    def middle(self) -> tuple:
        lo, hi = self.span
        return (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, self.floor

    @cached_property
    def ground(self) -> dict[tuple, float]:
        """Height of the ground in every cell, brought in from around the house."""
        known = {}
        for i, k in {(i + a, k + b) for i, k in self.cells for a, b in AROUND} - self.cells:
            z = earth(self.site, (i + 0.5) * CELL, (k + 0.5) * CELL, self.floor + 1)
            if z is not None:
                known[i, k] = z
        out, edge = {}, known
        while edge:
            row: dict[tuple, list] = {}
            for (i, k), z in edge.items():
                for a, b in AROUND:
                    if (c := (i + a, k + b)) in self.cells and c not in out:
                        row.setdefault(c, []).append(z)
            edge = {c: sum(zs) / len(zs) for c, zs in row.items()}
            out |= edge
        for _ in range(12):  # what came from different sides meets softly
            out = {c: (z + sum(near := [out.get((c[0] + a, c[1] + b), known.get((c[0] + a, c[1] + b), z)) for a, b in AROUND])) / (1 + len(near))
                   for c, z in out.items()}
        return out or dict.fromkeys(self.cells, self.floor)

    def holds(self, t, spare: float = KERB) -> bool:
        x, y, z = ((t[0][i] + t[1][i] + t[2][i]) / 3 for i in range(3))
        c = cell(x, y)
        if c not in self.cells:
            return False
        ground = self.ground.get(c, self.floor)
        if z < ground - 4:  # a tunnel, a cellar of somebody else
            return False
        if z > ground + spare:
            return True
        n = geo.normal(t)
        return n[2] < 0.7 * geo.length(n)

    def takes(self, p: Piece) -> bool:
        """Does a loose object go with the house, because it hung on it or stood on its steps?"""
        c = cell(*p.position[:2])
        return c in self.core or c in self.cells and p.box[0][2] > self.ground.get(c, self.floor) + 0.4

    def blocks(self) -> list[carve.Volume]:
        """The house as upright blocks, for what hides things."""
        left, out = set(self.cells), []
        while left:
            i, k = min(left)
            wide = 1
            while (i + wide, k) in left:
                wide += 1
            deep = 1
            while all((i + n, k + deep) in left for n in range(wide)):
                deep += 1
            left -= {(i + n, k + m) for n in range(wide) for m in range(deep)}
            x, y = i * CELL, k * CELL
            out.append(carve.prism(shell.rectangle(x, y, x + wide * CELL, y + deep * CELL), self.floor - 1, self.floor + 80, "the house"))
        return out

    def bare(self, standing) -> set:
        """Cells without ground. `standing(x, y, z)` tells the height of what is left below a point, or None."""
        out = set()
        for c, z in self.ground.items():
            left = standing((c[0] + 0.5) * CELL, (c[1] + 0.5) * CELL, z + 1.0)
            if left is None or left < z - 0.3:
                out.add(c)
        return out


def earth(site: Site, x: float, y: float, z: float) -> float | None:
    """The ground at a spot: the surface somebody stands on, who may stand a little lower or higher than the point."""
    found = [z + 4 - h.distance for h in site.solid.all((x, y, z + 4.0), DOWN, 8.0) if h.normal[2] > 0.6]  # the underside of a slab looks down
    below = [f for f in found if f <= z + 0.6]
    return max(below) if below else min(found, default=None)


def plot(house: House, bare: set, pack, archetypes: list, look: str = "concrete") -> float:
    """Closes the ground where the house stood, a finger below what is left around it. Adds the files to the package; returns square metres."""
    if not bare:
        return 0.0
    name = f"{pack.name}_plot"
    kind = surfaces.surface(look, name)
    wide = bare | {c for i, k in bare for a, b in AROUND if (c := (i + a, k + b)) in house.ground}
    at = house.middle

    def corner(i: int, k: int) -> tuple:
        zs = [z for a in (-1, 0) for b in (-1, 0) if (z := house.ground.get((i + a, k + b))) is not None]
        return i * CELL - at[0], k * CELL - at[1], sum(zs) / len(zs) - 0.02 - at[2]
    mesh, hit = drawable.Mesh(), bounds.Mesh()
    mesh.looks = set()
    for i, k in sorted(wide):
        a, b, c, d = corner(i, k), corner(i + 1, k), corner(i + 1, k + 1), corner(i, k + 1)
        for t in ((a, b, c), (a, c, d)):
            n = geo.unit(geo.normal(t))
            shell.face(mesh, t, kind, n, shell.outdoors)
            shell.solid(hit, t, kind, n)
    model = drawable.Drawable(name, {"High": mesh}, {"High": 300.0})
    model.collision = [hit]
    low, high, _, _ = model.box()
    archetypes.append(build.archetype(name, low, high, 300.0, textures=f"{name}_txd", physics=name))
    pack.add(f"{name}.ydr", model.to_xml())
    folder = house.site.work.folder / f"{name}_txd"
    pack.add(f"{name}_txd.ytd", drawable.dictionary_xml(surfaces.encode([kind], folder)), house.site.work.folder)
    e = meta.new("CEntityDef", archetypeName=name, flags=places.STATIC, position=at, rotation=geo.stored(geo.IDENTITY), lodDist=300.0, guid=meta.name_hash(name))
    m = meta.new("CMapData", name=name, entities=[e], contentFlags=1)
    m["entitiesExtentsMin"], m["entitiesExtentsMax"] = geo.world_box(low, high, at, geo.IDENTITY)
    m["streamingExtentsMin"], m["streamingExtentsMax"] = geo.grow(m["entitiesExtentsMin"], m["entitiesExtentsMax"], 300.0)
    pack.add(f"{name}.ymap", meta.to_xml(m))
    pack.imaps[name] = [pack.name]
    return round(len(bare) * CELL * CELL, 1)

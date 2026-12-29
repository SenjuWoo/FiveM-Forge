"""A place in the city where a door is to go: what stands there, which wall is meant, and how much room is behind it.

    with Work() as work:
        s = Site((100.0, -200.0, 30.0), work)              # everything of the installed game around the point
        w = s.wall((100.0, -200.0, 30.0), 1.4, 2.3)         # Wall: where the opening goes and which way it looks
        s.room(w, 8.0, 6.0, 3.0)                            # the largest room up to that size which stays inside the building

Every copy of a map file counts (twins), because which of them a client shows is not known here. The files stay in the cache of this PC.
"""
from __future__ import annotations

import math
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Self

from .. import place, rage, vanilla
from ..util import ForgeError
from . import bounds, carve, cutmodel, drawn, geo, merge, meta, models, twins
from .rays import Tree

NEAR = ("LODTYPES_DEPTH_HD", "LODTYPES_DEPTH_ORPHANHD")
DOWN, UP = (0.0, 0.0, -1.0), (0.0, 0.0, 1.0)
REACH = 12.0       # metres from the point to a wall that can still be meant
SLIDE = 1.5        # how far along the wall the opening may move to a better spot
STEP = 0.25
HIGH = 0.35        # a kerb or a step nobody stumbles over
SIGHTS = (UP, *((math.cos(math.radians(a)) * r, math.sin(math.radians(a)) * r, up) for r, up, n in ((1.0, 0.0, 8), (0.7, 0.714, 4))
                for a in range(23 if n == 4 else 0, 360, 360 // n)))  # up, eight ways to the side, four between them
ENOUGH = 8         # of these thirteen looks end at the back of a wall or roof: inside


@dataclass
class Piece:
    """One object the maps of the game place."""
    model: str
    position: tuple
    turn: tuple
    scale: tuple          # x y z
    box: tuple            # in the world
    lod: float            # metres at which its far model takes over
    maps: list = field(default_factory=list)  # every ymap that places it
    far: tuple | None = None                  # (ymap, number of the entity) of the model that stands for it from afar
    file: Path | None = None
    kind: str = ""        # ydr, ydd or yft
    book: str = ""        # the ydd it lies in
    own: str = ""         # the model that takes its place in the resource, when it got one
    gone: bool = False    # taken out of the maps

    def world(self, p) -> tuple:
        s = self.scale
        return geo.add(self.position, geo.rotate(self.turn, (p[0] * s[0], p[1] * s[1], p[2] * s[2])))

    def local(self, job: cutmodel.Job) -> cutmodel.Job:
        return job.within(self.position, self.turn, self.scale)

    @property
    def file_name(self) -> str:
        return f"{self.book or self.model}.{self.kind}"

    @property
    def only(self) -> str | None:
        """Which model of a dictionary it is."""
        return self.model if self.kind == "ydd" else None


@dataclass
class Wall:
    """Where an opening goes. `frame` stands on the ground in the plane of the wall and looks out."""
    frame: carve.Frame
    width: float
    height: float
    away: float            # from the asked point
    moved: float           # along the wall, to a better spot
    full: float            # share of the opening that is wall now, 0 to 1
    out: float             # how far something of the wall stands out in the opening
    deep: float            # how far back the wall steps in the opening
    models: list           # what the wall belongs to, the largest share first
    notes: list = field(default_factory=list)


@lru_cache(maxsize=64)
def _types(at: str) -> dict:
    """{hash of an archetype: its row} of a ytyp of the game, named by its path inside the archives."""
    path = place.fetch([at]).get(at)
    return {meta.name_hash(a["name"]): a for a in meta.load(path)["archetypes"]} if path else {}


@lru_cache(maxsize=1)
def _books() -> dict[int, str]:
    return {meta.name_hash(n): n for (n,) in vanilla._ask("SELECT name FROM files WHERE kind = 'ydd'")}


def dictionary(model: str) -> str:
    """The ydd a model of the game lies in, or nothing. The far models of the city have only numbers for names, their files have names."""
    h = meta.name_hash(model)
    row = vanilla.archetype(h)
    a = _types(row["at"]).get(h) if row and row.get("at") else None
    if not a or a["assetType"] != "ASSET_TYPE_DRAWABLEDICTIONARY":
        return ""
    return _books().get(meta.name_hash(a["drawableDictionary"]), "")


def _every(kind: str, lo, hi) -> list[str]:
    """Map files whose box meets this one, with every copy the game has of them."""
    boxes = place._boxes(place._home())[kind]
    return [n for n, b in boxes.items() if all(b[i] <= hi[i] and b[i + 3] >= lo[i] for i in range(3))]


class Work:
    """Files of the game as XML, which several openings change one after the other: what the first one cut is still cut for the second."""

    def __init__(self):
        self._home = tempfile.TemporaryDirectory(prefix="forge-site-")
        self.folder = Path(self._home.name)
        self.roots: dict[str, ET.Element] = {}
        self.maps: dict[str, dict] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_) -> None:
        self._home.cleanup()

    def convert(self, files: dict[str, Path]) -> None:
        """Makes the XML of these files, {file name: path}, with their textures beside them, as far as it is not there yet."""
        def one(job):
            name, path = job
            rage.to_xml(path, self.folder / f"{name}.xml")
            pictures = self.folder / path.name.rsplit(".", 1)[0]  # called like the file it came from, and that one has a number of the cache
            if pictures.is_dir():
                pictures.rename(self.folder / name.rsplit(".", 1)[0])
        todo = [j for j in files.items() if not (self.folder / f"{j[0]}.xml").is_file()]
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(one, todo))

    def root(self, name: str) -> ET.Element:
        """The XML of a converted file; whoever cuts it changes what later calls get."""
        if name not in self.roots:
            self.roots[name] = ET.parse(self.folder / f"{name}.xml").getroot()
        return self.roots[name]

    def map(self, name: str, path: Path) -> dict:
        """A ymap with every field, to be changed."""
        if name not in self.maps:
            self.maps[name] = merge.read(path)
        return self.maps[name]


class Site:
    def __init__(self, at, work: Work, radius: float = 9.0, up: float = 30.0):
        if not vanilla.ready():
            raise ForgeError("this needs the index of your game", "about a minute, once; the game is only read", next="fivemforge vanilla index")
        x, y, z = at
        self.at, self.radius = (float(x), float(y), float(z)), radius
        self.lo, self.hi = (x - radius, y - radius, z - 6.0), (x + radius, y + radius, z + up)
        self.pieces, self.interiors = self._pieces()
        self.collision = {n: p for n, p in place.extract("ybn", self._solids()).items()}
        self.work = work
        self._seen: Tree | None = None
        self._solid: Tree | None = None
        self._shell: Tree | None = None
        self._known: dict[tuple, bool] = {}

    # ---- reading the game ---------------------------------------------------------------------------------------------------

    def _solids(self) -> list[str]:
        """Collision of the place in every copy and every detail level; that of interiors has its own zero and is left out."""
        rooms = set(place._boxes(place._home())["interiors"])
        return [n for n in _every("ybn", self.lo, self.hi) if twins.split(n)[1].split("@")[-1] not in rooms and n.split("@")[-1] not in rooms]

    def _pieces(self) -> tuple[list[Piece], list[dict]]:
        found: dict[tuple, Piece] = {}
        rooms: dict[tuple, dict] = {}
        for name, m in place._maps(_every("ymap", self.lo, self.hi)).items():
            for e in m["entities"]:
                if e["lodLevel"] not in NEAR:
                    continue
                d, inside = models.find(e["archetypeName"]), e["_type"] == "CMloInstanceDef"
                if not d:
                    continue
                turn, scale = geo.world(e["rotation"], mlo=inside), (e["scaleXY"], e["scaleXY"], e["scaleZ"])
                spot = tuple(round(c, 1) for c in e["position"])
                if inside:
                    if math.dist(e["position"], self.at) < 60:
                        rooms.setdefault((d["name"], spot), {"interior": d["name"], "at": [round(c, 2) for c in e["position"]], "ymap": name, "turn": turn})
                    continue
                box = geo.world_box(d["lo"], d["hi"], e["position"], turn, e["scaleXY"], e["scaleZ"])
                if any(box[0][i] > self.hi[i] or box[1][i] < self.lo[i] for i in range(3)):
                    continue
                p = found.setdefault((d["name"], spot, tuple(round(c, 2) for c in turn)),
                                     Piece(d["name"], e["position"], turn, scale, box, e["lodDist"] if e["lodDist"] > 0 else d["lod"]))
                p.maps.append(name)
                if m["parent"] and e["parentIndex"] >= 0 and e["flags"] & 8:
                    p.far = (models.title(m["parent"]).lower(), e["parentIndex"])
        return self._files(list(found.values())), list(rooms.values())

    @staticmethod
    def _files(rows: list[Piece]) -> list[Piece]:
        """Finds the file of every piece."""
        for p in rows:
            for kind in ("ydr", "yft"):
                if vanilla.file(p.model, kind):
                    p.kind = kind
                    break
            else:
                p.book = dictionary(p.model)
                p.kind = "ydd" if p.book else ""
        for kind in ("ydr", "ydd", "yft"):
            files = place.extract(kind, sorted({p.book or p.model for p in rows if p.kind == kind}))
            for p in rows:
                if p.kind == kind:
                    p.file = files.get(p.book or p.model)
        return rows

    def far(self, pieces) -> list[Piece]:
        """The far models that stand for these pieces, and the farther ones that stand for those."""
        out: dict[tuple, Piece] = {}
        todo = {p.far for p in pieces if p.far}
        while todo:
            files = place.extract("ymap", sorted({n for n, _ in todo}))
            maps = {n: meta.load(p) for n, p in files.items()}
            above = set()
            for n, i in todo:
                e = maps[n]["entities"][i] if n in maps and i < len(maps[n]["entities"]) else None
                d = e and models.find(e["archetypeName"])
                if not d:
                    continue
                turn = geo.world(e["rotation"])
                p = Piece(d["name"], e["position"], turn, (e["scaleXY"], e["scaleXY"], e["scaleZ"]),
                          geo.world_box(d["lo"], d["hi"], e["position"], turn, e["scaleXY"], e["scaleZ"]), e["lodDist"] if e["lodDist"] > 0 else d["lod"], [n])
                out.setdefault((p.model, tuple(round(c, 1) for c in p.position)), p)
                if e["parentIndex"] >= 0:
                    above.add((models.title(maps[n]["parent"]).lower() if maps[n]["parent"] and e["flags"] & 8 else n, e["parentIndex"]))
            todo = above
        return self._files(list(out.values()))

    def models(self, pieces) -> None:
        self.work.convert({p.file_name: p.file for p in pieces if p.file and p.kind in ("ydr", "ydd")})

    def solids(self, names) -> None:
        self.work.convert({f"{n}.ybn": self.collision[n] for n in names})

    def surfaces(self, p: Piece, level: str = "High"):
        """(three corners in the world, opaque) of a piece."""
        if p.file is None or p.kind not in ("ydr", "ydd"):
            return
        quick = drawn.load(p.file) if p.kind == "ydr" and p.file_name not in self.work.roots else None
        if quick is None:
            self.models([p])
        for t, opaque in quick.surfaces(level) if quick else cutmodel.surfaces(self.work.root(p.file_name), p.only, level):
            yield tuple(p.world(c) for c in t), opaque

    @property
    def seen(self) -> Tree:
        """What can be seen here: every opaque surface, with its piece."""
        if self._seen is None:
            self.models([p for p in self.pieces if p.kind == "ydd"])
            self._seen = Tree((t, p) for p in self.pieces for t, opaque in self.surfaces(p) if opaque and self.here(t))
        return self._seen

    @property
    def shell(self) -> Tree:
        """The buildings here from the ground to the roof, also where they are far away."""
        if self._shell is None:
            houses = [p for p in self.pieces if place.house(p.model, "prop", [b - a for a, b in zip(*p.box)])]
            self._shell = Tree((t, p) for p in houses for t, opaque in self.surfaces(p) if opaque)
        return self._shell

    @property
    def solid(self) -> Tree:
        """What stops somebody here: the base collision in its newest copies, with the name of the file."""
        if self._solid is None:
            names = twins.newest([n for n in self.collision if "@" not in n])
            self._solid = Tree((t, n) for n in names for t in skin(self.collision[n]) if self.here(t))
        return self._solid

    def here(self, t) -> bool:
        return all(min(p[k] for p in t) <= self.hi[k] and max(p[k] for p in t) >= self.lo[k] for k in range(3))

    # ---- which wall ---------------------------------------------------------------------------------------------------------

    def ground(self, x: float, y: float, z: float, up: float = 1.6) -> float | None:
        """Where somebody stands at this spot: the first solid surface below a point a little above."""
        hit = self.solid.first((x, y, z + up), DOWN, up + 8.0)
        return z + up - hit.distance if hit and abs(hit.normal[2]) > 0.6 else None

    def doorstep(self, f: carve.Frame, x: float = 0.0, down: float = 0.0) -> float | None:
        """The ground before an opening: its highest point up to the wall. Paving that rises towards a house would be cut away with what stands
        out of the wall, and leave a gap nobody can step on."""
        foot = self.ground(*f.world(x, 0.6, down))
        near = [z for y in (0.4, 0.2, 0.05) if (z := self.ground(*f.world(x, y, down))) is not None] if foot is not None else []
        return max([foot, *(z for z in near if foot < z <= foot + STEP)]) if foot is not None else None

    def candidates(self, at, height: float) -> list[tuple]:
        """[(distance, direction it looks, plane)] of the upright surfaces around a point, one row for each plane."""
        found: dict[tuple, list] = {}
        for p in self.pieces:
            lo, hi = p.box
            if any(lo[i] - REACH > at[i] or hi[i] + REACH < at[i] for i in (0, 1)) or not place.house(p.model, "prop", [b - a for a, b in zip(lo, hi)]):
                continue
            for t, opaque in self.surfaces(p):
                n = geo.normal(t)
                size = geo.length(n)
                if not opaque or size < 0.02 or abs(n[2]) > 0.25 * size or max(c[2] for c in t) < at[2] + 0.4 or min(c[2] for c in t) > at[2] + height:
                    continue
                flat = geo.unit((n[0], n[1], 0.0))
                d = geo.dot(flat, at) - geo.dot(flat, t[0])  # in front of the surface
                if not -0.4 <= d <= REACH:
                    continue
                away = _flat_distance(at, t)
                if away <= REACH:
                    key = round(math.degrees(math.atan2(-flat[0], flat[1])) / 3) % 120, round(geo.dot(flat, t[0]) / 0.15)
                    found.setdefault(key, []).append((away, size / 2, flat, geo.dot(flat, t[0]), p))
        rows = []
        for faces in found.values():
            share = sum(f[1] for f in faces)
            if share < 0.8:
                continue  # a ledge or a window frame
            n = geo.unit(tuple(sum(f[2][k] * f[1] for f in faces) for k in range(3)))
            rows.append((min(f[0] for f in faces), n, sum(f[3] * f[1] for f in faces) / share, share))
        return sorted(rows, key=lambda r: r[0])

    def wall(self, at, width: float, height: float, heading: float | None = None, sill: float = 0.0, hang: bool = False) -> Wall:
        """The wall somebody at this point means. `heading` is where the door looks, when they said it. `sill` is the height of the opening over
        the ground; with `hang` the height of the point itself is meant, and there need be no ground."""
        ground = None if hang else self.ground(*at)
        z = (at[2] if ground is None else ground) + sill
        rows = self.candidates((at[0], at[1], z), height)
        if heading is not None:
            a = math.radians(heading)
            want = (-math.sin(a), math.cos(a), 0.0)
            rows = [r for r in rows if geo.dot(r[1], want) > 0.94]
        best = None
        for away, n, plane, _ in rows[:14]:
            if best and away > best[0] + 1.0:
                break
            w = self._fit(at, z, n, plane, width, height, None if hang else sill)
            if w and (best is None or w.away + (1 - w.full) * 4 + w.moved < best[0]):
                best = (w.away + (1 - w.full) * 4 + w.moved, w)
        if best is None:
            near = "" if not rows else f"; the nearest surface is {rows[0][0]:.1f} m away and has no {width:g} x {height:g} m of wall with ground in front of it"
            near += self._open_already(at)
            raise ForgeError(f"no wall for an opening within {REACH:g} m of {at[0]:g} {at[1]:g} {at[2]:g}" + near,
                             "stand in front of the wall in the game, one step away, and copy where you stand; smaller --width and --height help too",
                             next=f"fivemforge vanilla view {at[0]:g} {at[1]:g} {at[2]:g} --radius 25 --out views")
        return best[1]

    def _open_already(self, at) -> str:
        """An interior the game has itself near a place: there is nothing to cut, one walks into it."""
        rows = [(math.dist(at[:2], r["at"][:2]), r["interior"]) for r in self.interiors]
        away, name = min(rows, default=(99, ""))
        return f". The game has an open interior {away:.0f} m from here, {name}: walk in, or change it (fivemforge plan \"use an interior of the game\")" if away < 20 else ""

    def _fit(self, at, z: float, n, plane: float, width: float, height: float, sill: float | None) -> Wall | None:
        heading = math.degrees(math.atan2(-n[0], n[1])) % 360
        d = geo.dot(n, at) - plane
        foot = geo.sub(at, geo.scale(n, d))
        base, best = carve.Frame((foot[0], foot[1], z), heading), None
        for k in range(int(SLIDE / STEP) * 2 + 1):
            slide = (k + 1) // 2 * STEP * (1 if k % 2 else -1)
            f = carve.Frame(base.world(slide, 0, 0), heading)
            grounds = [z] if sill is None else [self.doorstep(f, x, -sill) if sill == 0 else self.ground(*f.world(x, 0.6, -sill)) for x in (-width / 2, 0.0, width / 2)]
            if None in grounds or max(grounds) - min(grounds) > (HIGH if sill == 0 else 2.0) or abs(max(grounds) + (sill or 0) - z) > 2.5:
                continue
            f = carve.Frame((*f.foot[:2], max(grounds) + (sill or 0.0)), heading)
            seen = self.front(f, width, height)
            if seen["full"] < 0.45 or sill == 0 and not self._free(f, width):
                continue
            worth = seen["full"] - abs(slide) * 0.12 - max(0.0, seen["out"] - 0.1) * 0.5
            if best is None or worth > best[0] + 1e-6:
                best = (worth, f, seen, slide, max(grounds) - min(grounds))
        if best is None:
            return None
        _, f, seen, slide, steep = best
        w = Wall(f, width, height, round(abs(d), 2), round(abs(slide), 2), round(seen["full"], 2), seen["out"], seen["deep"], seen["models"])
        if slide:
            w.notes.append(f"moved {abs(slide):.2f} m along the wall to where more of it is flat")
        if steep > 0.08 and sill == 0:
            w.notes.append(f"the ground falls {steep:.2f} m along the opening: the doorstep lies at its highest point")
        return w

    def beside(self, w: Wall, by: float) -> Wall | None:
        """The same opening `by` metres further along its wall, when the wall, the ground and the way to it are as good there."""
        f = carve.Frame(w.frame.world(by, 0, 0), w.frame.heading)
        ground = self.doorstep(f)
        if ground is None or abs(ground - f.foot[2]) > HIGH or not self._free(f, w.width):
            return None
        f = carve.Frame((*f.foot[:2], ground), f.heading)
        seen = self.front(f, w.width, w.height)
        if seen["full"] < max(0.9, w.full - 0.05) or seen["out"] > w.out + 0.1:
            return None
        return Wall(f, w.width, w.height, w.away, round(w.moved + abs(by), 2), round(seen["full"], 2), seen["out"], seen["deep"], seen["models"],
                    [f"moved {w.moved + abs(by):.2f} m along the wall to where a room fits behind it"])

    def front(self, f: carve.Frame, width: float, height: float) -> dict:
        """What stands in the opening now, seen from the street."""
        inward, depths, share = geo.scale(f.out, -1), [], {}
        spots = [(-width / 2 + 0.04 + (width - 0.08) * i / 6, 0.06 + (height - 0.12) * k / 7) for i in range(7) for k in range(8)]
        for x, up in spots:
            hit = self.seen.first(f.world(x, 0.9, up), inward, 2.4)
            if hit:
                depths.append(0.9 - hit.distance)
                share[hit.what.model] = share.get(hit.what.model, 0) + 1
        on = [d for d in depths if abs(d) < 0.4]
        return {"full": len(on) / len(spots), "out": round(max([*on, 0.0]), 3), "deep": round(-min([*on, 0.0]), 3), "models": sorted(share, key=share.get, reverse=True)}

    def _free(self, f: carve.Frame, width: float) -> bool:
        """Can somebody stand in front of it?"""
        way = f.right
        return all(self.solid.first(f.world(-width / 2, y, up), way, width) is None for y in (0.7, 1.1) for up in (0.6, 1.5))

    # ---- how much room is behind it -------------------------------------------------------------------------------------------

    def within(self, p) -> bool:
        """Is a point inside a building? From inside, its shell shows its back: a roof from below, walls from behind. Many buildings of the
        game have holes where nobody looks, or a ledge inside, so most of the looks decide and not every one."""
        yes = no = 0
        for way in SIGHTS:
            hit = self.shell.first(p, way, 400.0)
            if hit and geo.dot(hit.normal, way) > 0:
                yes += 1
            else:
                no += 1
            if yes >= ENOUGH or no > len(SIGHTS) - ENOUGH:
                break
        return yes >= ENOUGH

    def room(self, w: Wall, wide: float, deep: float, tall: float, least=(2.4, 2.4, 2.3)) -> dict | None:
        """{"x0", "x1", "depth", "height"} of the largest room behind the opening that stays inside the building, in the frame of the opening.
        The height goes down before the floor space does. None when there is no room of the least size."""
        f, best = w.frame, None

        def free(x0, x1, depth, up) -> bool:
            xs = [x0 + (x1 - x0) * i / 4 for i in range(5)]
            ys = [-0.45 - (depth - 0.45) * i / 4 for i in range(5)]
            return all(self._inside(f, round(x, 2), round(y, 2), h) for x in xs for y in ys for h in (0.4, up))
        for up in sorted({tall, 2.7, 2.4, least[2]} - {h for h in (2.7, 2.4) if h > tall}, reverse=True):
            for k in range(9):
                scale = 1 - k * 0.09
                a, b = max(wide * scale, least[0], w.width + 0.6), max(deep * scale, least[1])
                for shift in (0.0, -0.2, 0.2, -0.35, 0.35):
                    x0, x1 = -a / 2 + a * shift, a / 2 + a * shift
                    if x0 > -w.width / 2 - 0.3 or x1 < w.width / 2 + 0.3:
                        continue
                    if (best is None or a * b > best["_area"] + 0.05) and free(x0, x1, b, up):
                        best = {"x0": round(x0, 2), "x1": round(x1, 2), "depth": round(b, 2), "height": round(up - 0.05, 2), "_area": a * b}
            if best and best["_area"] > 0.5 * wide * deep:
                break
        return {k: v for k, v in best.items() if k != "_area"} if best else None

    def _inside(self, f: carve.Frame, x: float, y: float, up: float) -> bool:
        p = f.world(x, y, up)
        key = tuple(round(c, 2) for c in p)
        if key not in self._known:
            self._known[key] = self.within(p)
        return self._known[key]

    # ---- the files -----------------------------------------------------------------------------------------------------------

    def meeting(self, boxes: list) -> list[Piece]:
        """Pieces whose box meets one of these."""
        return [p for p in self.pieces if any(all(p.box[0][i] <= b[1][i] and p.box[1][i] >= b[0][i] for i in range(3)) for b in boxes)]

    def maps(self) -> dict[str, Path]:
        """Every ymap whose box meets the place."""
        return place.extract("ymap", _every("ymap", self.lo, self.hi))


def skin(path: Path):
    """Every solid surface of a ybn as three corners in the world."""
    for part in bounds.load(path)["parts"]:
        v = part.vertices
        for a, b, c, _ in part.triangles:
            yield v[a], v[b], v[c]


def _flat_distance(at, t) -> float:
    """Metres on the map from a point to a surface."""
    best = 1e9
    for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
        d = (b[0] - a[0], b[1] - a[1])
        long = d[0] * d[0] + d[1] * d[1]
        s = 0.0 if long < 1e-9 else min(max(((at[0] - a[0]) * d[0] + (at[1] - a[1]) * d[1]) / long, 0.0), 1.0)
        best = min(best, math.hypot(at[0] - a[0] - d[0] * s, at[1] - a[1] - d[1] * s))
    return best

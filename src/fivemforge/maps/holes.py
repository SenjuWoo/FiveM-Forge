"""Holes in buildings of the game, written into every file that has a part in them, and the proof that somebody can walk through.

    with Work() as work:
        cutter = Cutter(work, pack)
        cutter.cut(site, [Hole(foot, 90.0, 1.4, 2.3)], rooms)     # rooms: volumes behind the holes that have to be empty
        cutter.finish(); pack.write()
        verify(site, holes, pack.root / "stream")                  # {what was tested: "ok" or what is wrong}

A building is more than its model: collision in three levels of detail, layers of dirt and light on the wall, occluders, and older and newer
copies of all of it. A hole in only one of them is a door nobody can walk through, or one that closes when somebody steps back.
"""
from __future__ import annotations

import copy
import shutil
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .. import place, rage, vanilla
from ..util import ForgeError
from . import carve, cutmodel, cutsolid, drawn, geo, merge, meta, models, occluders, twins
from .pull import earthen
from .rays import Tree
from .site import NEAR, Piece, Site, Work, _types, skin

LOOSE = ("prop_", "p_", "v_ret_", "v_ind_", "v_res_", "ng_proc_", "des_")  # models that stand in many places
LARGE = 12.0      # metres: a loose object up to here is taken away, a larger one gets the hole
FAR = 1.0         # metres: how exact the ground of a far model is
STEP = 0.26       # metres somebody walks up without a jump


@dataclass
class Hole:
    """An opening. The foot lies in the surface of the wall, at the bottom of the opening; `heading` is where somebody looks who walks out."""
    foot: tuple
    heading: float
    width: float
    height: float
    back: float = 0.1     # the sides of the hole are closed up to here, behind the wall
    depth: float = 1.0    # everything up to here is taken away
    front: float = 0.4    # and what stands out before the wall
    door: bool = True     # somebody walks through it; a window needs no floor

    @property
    def frame(self) -> carve.Frame:
        return carve.Frame(self.foot, self.heading)

    def job(self) -> cutmodel.Job:
        f = self.frame
        plane = carve.Plane(f.out, geo.dot(f.out, f.world(0, -self.back, 0)))
        return cutmodel.Job(f.block(-self.width / 2, self.width / 2, -self.depth, self.front, 0.0, self.height), back=plane)


def loose(p: Piece) -> bool:
    """Is this an object that stands before or in the building, and not a part of it?"""
    d = models.find(p.model)
    return p.model.lower().startswith(LOOSE) or bool(d and d["kind"] in ("door", "movable"))


def shared(p: Piece) -> bool:
    """Is this model placed elsewhere too? The parts of a building carry the name of their block, as the map does that places them."""
    block = twins.split(p.maps[0])[1].split("_")[0].rstrip("0123456789")
    return loose(p) or not twins.split(p.model)[1].startswith(block)


def reaches(p: Piece, volumes: list) -> bool:
    """Does the box of an object, as it is turned, reach into one of the volumes?"""
    d = models.find(p.model)
    if not d:
        return False
    back, planes = geo.conj(p.turn), []
    for k in range(3):
        axis = tuple(float(i == k) for i in range(3))
        planes += [carve.Plane(axis, d["hi"][k] * p.scale[k]), carve.Plane(geo.scale(axis, -1), -d["lo"][k] * p.scale[k])]
    own = carve.Volume(planes).within(geo.rotate(back, geo.scale(p.position, -1)), back)
    return any(occluders.meets(own, v) for v in volumes)


def movable(p: Piece) -> bool:
    return loose(p) and max(b - a for a, b in zip(*p.box)) < LARGE


def in_the_way(site: Site, holes: list[Hole], rooms: list = ()) -> list[str]:
    """Models of the objects that go because they stand in an opening, before it or in a room."""
    volumes = [*(h.job().volume for h in holes), *rooms]
    return sorted({p.model for p in site.meeting([v.box() for v in volumes]) if not p.gone and movable(p) and reaches(p, volumes)})


def _area(rows: list) -> float:
    return sum(geo.length(geo.normal(t)) for t in rows) / 2


def _text(root: ET.Element) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def _touches(ybn: str, v: carve.Volume) -> bool:
    b, (lo, hi) = place._boxes(place._home())["ybn"][ybn], v.box()
    return all(b[i] <= hi[i] and b[i + 3] >= lo[i] for i in range(3))


class Cutter:
    """Collects every change of one resource, for as many places as it has, and puts the files into its package once."""

    def __init__(self, work: Work, pack):
        self.work, self.pack = work, pack
        self.files: dict[str, bool] = {}          # file name: does it bring textures
        self.changed: set[str] = set()            # ymaps
        self.archetypes: list[dict] = []
        self.thinned: set[int] = set()            # far models that lost what they had of a house

    def cut(self, site: Site, holes: list[Hole], rooms: list = (), solid: list | None = None, hidden: list | None = None,
            only: Callable[[Piece], bool] = lambda p: True) -> dict:
        """Takes the holes out of everything here. `rooms` are emptied of what can be seen, `solid` of what is solid, `hidden` of occluders
        (both like `rooms` when nothing is said): an interior brings its own walls, so nothing is closed there. `only` says which models."""
        lined = [h.job() for h in holes]
        seen, hard = [*lined, *map(cutmodel.Job, rooms)], [*lined, *map(cutmodel.Job, rooms if solid is None else solid)]
        out = {"models": [], "collision": [], "removed": [], "occluders": {}, "notes": []}
        self._models(site, seen, [j.volume for j in seen], out, only)
        names = [n for n in site.collision if any(_touches(n, j.volume) for j in hard)]
        site.solids(names)
        for n in names:
            done = cutsolid.cut(self.work.root(f"{n}.ybn"), hard)
            if done:
                self.files[f"{n}.ybn"] = False
                out["collision"].append({"file": f"{n}.ybn", **done})
        self._blind(site, [*(j.volume for j in lined), *(rooms if hidden is None else hidden)], out)
        return {k: v for k, v in out.items() if v}

    # ---- a house that goes -------------------------------------------------------------------------------------------------------------

    def pull(self, site: Site, house) -> dict:
        """Takes a house (pull.House) out of everything that shows it, near by and from afar, and out of the collision and what hides things."""
        out = {"models": [], "from_afar": [], "collision": [], "removed": [], "occluders": {}, "notes": []}
        gone, copies, touched, lo, hi = [], [], [], *house.span
        inside = [p for p in site.pieces if all(p.box[0][i] <= hi[i] and p.box[1][i] >= lo[i] for i in (0, 1))]
        for p in inside:
            if loose(p):
                if house.takes(p):
                    gone.append(p)
                continue
            if earthen(p.model):
                continue
            rows = [t for t, _ in site.surfaces(p)]
            hit = [t for t in rows if house.holds(t)]
            if not hit:
                continue
            touched.append(p)
            if _area(hit) > 0.98 * _area(rows):
                gone.append(p)
                continue
            one = shared(p)
            root = copy.deepcopy(self.work.root(p.file_name)) if one else self._root(site, p)
            count = cutmodel.drop(root, lambda t, p=p: house.holds([p.world(c) for c in t]), p.only)
            if one:
                copies.append((p, root))
            else:
                self.files[p.file_name] = True
            out["models"].append({"model": p.model, "triangles": count, "area": round(_area(hit), 1)})
        for p in site.far(touched):
            if p.file is None or p.kind not in ("ydr", "ydd") or not any(house.holds(t, FAR) for t, _ in site.surfaces(p)):
                continue
            count = cutmodel.drop(self._root(site, p), lambda t, p=p: house.holds([p.world(c) for c in t], FAR), p.only)
            self.files[p.file_name] = True
            self.thinned.add(meta.name_hash(p.model))
            out["from_afar"].append({"model": p.model, "triangles": count, "seen_until_m": round(p.lod)})
        self._maps(gone, copies, out)
        for n, path in site.collision.items():
            def part(skin_) -> bool:
                return sum(map(house.holds, skin_)) * 2 > len(skin_)
            if f"{n}.ybn" not in self.work.roots and not any(house.holds(t) for t in skin(path)):
                continue
            site.solids([n])
            if count := cutsolid.drop(self.work.root(f"{n}.ybn"), part):
                self.files[f"{n}.ybn"] = False
                out["collision"].append({"file": f"{n}.ybn", "parts": count})
        self._blind(site, house.blocks(), out)
        return {k: v for k, v in out.items() if v}

    def _root(self, site: Site, p: Piece) -> ET.Element:
        site.models([p])
        return self.work.root(p.file_name)

    def _blind(self, site: Site, volumes: list, out: dict) -> None:
        for n, path in site.maps().items():
            m = self.work.maps.get(n) or meta.load(path)
            if any(occluders.found(m, volumes)) and (done := occluders.clear(self.work.map(n, path), volumes)):
                self.changed.add(n)
                out["occluders"][n] = done

    # ---- models -------------------------------------------------------------------------------------------------------------

    def _models(self, site: Site, jobs: list, volumes: list, out: dict, only: Callable[[Piece], bool]) -> None:
        near = [p for p in site.meeting([v.box() for v in volumes]) if not p.gone and only(p)]
        site.models([p for p in near if not loose(p)])
        gone, copies = [], []
        for p in near:
            if movable(p):
                if reaches(p, volumes):
                    gone.append(p)
                continue
            if p.kind not in ("ydr", "ydd") or p.file is None:
                if reaches(p, volumes):
                    out["notes"].append(f"{p.model} reaches into the opening and is no plain model ({p.kind or 'its file was not found'}): it stays as it is")
                continue
            site.models([p])
            one = shared(p)  # only this one of the many gets the hole
            root = copy.deepcopy(self.work.root(p.file_name)) if one else self.work.root(p.file_name)
            done = cutmodel.cut(root, [p.local(j) for j in jobs], p.only)
            if not done:
                continue
            if one:
                copies.append((p, root))
            else:
                self.files[p.file_name] = True
            out["models"].append({"model": p.model, "triangles": done["triangles"], "area": done["area"], "seen_until_m": round(p.lod),
                                  **({"solid": True} if done.get("solid") else {})})
        if gone or copies:
            self._maps(gone, copies, out)

    def _maps(self, gone: list[Piece], copies: list, out: dict) -> None:
        """Changes the maps that place something which goes, or which gets a model of its own."""
        files = place.extract("ymap", sorted({m for p in [*gone, *(p for p, _ in copies)] for m in p.maps}))

        def rows(p: Piece, m: dict) -> list[int]:
            h = meta.name_hash(p.model)
            return [i for i, e in enumerate(m["entities"]) if meta.name_hash(e["archetypeName"]) == h and e["lodLevel"] in NEAR
                    and geo.length(geo.sub(e["position"], p.position)) < 0.05]
        for p, root in copies:
            own = f"{self.pack.name}_{len(self.archetypes) + 1}_{p.model}"[:60].lower()
            row = vanilla.archetype(p.model)
            a = _types(row["at"]).get(meta.name_hash(p.model)) if row and row.get("at") else None
            if a is None:
                out["notes"].append(f"{p.model} stands in other places too and the game's lists do not describe it: it stays closed")
                continue
            next(root.iter("Name")).text = own
            self.archetypes.append({**copy.deepcopy(a), "name": own, "assetName": own, "assetType": "ASSET_TYPE_DRAWABLE", "drawableDictionary": ""})
            pictures = self.work.folder / (p.book or p.model)
            if pictures.is_dir():
                shutil.copytree(pictures, self.work.folder / own)
            self.work.roots[f"{own}.ydr"] = root
            self.files[f"{own}.ydr"] = True
            p.own = own
            for n in (n for n in p.maps if n in files):
                m = self.work.map(n, files[n])
                for i in rows(p, m):
                    m["entities"][i]["archetypeName"] = own
                    self.changed.add(n)
            out["notes"].append(f"{p.model} stands in many places: only this one was cut, as {own}")
        for p in gone:
            p.gone = True
            out["removed"].append({"model": p.model, "at": [round(c, 2) for c in p.position]})
            if "streetlight" in p.model.lower():
                out["notes"].append(f"{p.model} is gone, its glow from afar is not: that lies in a lodlights map of the game")
        above: dict[tuple, int] = {}  # (map with the far models, number there): how many of its near models go
        for n, path in files.items():
            m = self.work.map(n, path)
            dropped = {i for p in gone if n in p.maps for i in rows(p, m)}
            for e in (m["entities"][i] for i in dropped):
                if m["parent"] and e["parentIndex"] >= 0 and e["flags"] & 8:
                    key = models.title(m["parent"]).lower(), e["parentIndex"]
                    above[key] = above.get(key, 0) + 1
            if dropped:
                merge.drop(m, dropped)
                self.changed.add(n)
        self._far(above, out)

    def _far(self, above: dict[tuple, int], out: dict) -> None:
        """A far model stands for one or more near ones. It goes with the last of them, sunk below the map, because the near ones count their
        places in its list; else it is told how many are left, or it never goes away near by."""
        wanted: dict[str, list] = {}  # map: [(name of the far model, place, how many went)]
        for (n, i), count in above.items():
            path = place.extract("ymap", [n]).get(n)
            if path is None or i >= len((m := self.work.map(n, path))["entities"]):
                continue
            e = m["entities"][i]
            for copy_ in twins.copies("ymap", n):
                row = (meta.name_hash(e["archetypeName"]), tuple(round(c, 1) for c in e["position"]), count)
                if row not in wanted.setdefault(copy_, []):
                    wanted[copy_].append(row)
        for n, path in place.extract("ymap", sorted(wanted)).items():
            m = self.work.map(n, path)
            for h, at, count in wanted[n]:
                for e in m["entities"]:
                    if meta.name_hash(e["archetypeName"]) != h or tuple(round(c, 1) for c in e["position"]) != at:
                        continue
                    e["numChildren"] = max(0, e["numChildren"] - count)
                    self.changed.add(n)
                    name = models.title(e["archetypeName"])
                    if e["numChildren"]:
                        note = f"{name} stands for several objects from afar: there it still shows what went"
                    else:
                        e["position"] = (*e["position"][:2], merge.HIDDEN)
                        note = f"from about {e['lodDist'] if e['lodDist'] > 0 else 500:.0f} m on, the model of the whole block still shows it: that one is part of the city" \
                            if e["parentIndex"] >= 0 else ""
                    if note and h not in self.thinned and note not in out["notes"]:
                        out["notes"].append(note)

    # ---- the files -------------------------------------------------------------------------------------------------------------

    def finish(self) -> None:
        """Puts everything that was changed into the package."""
        for name, pictured in self.files.items():
            self.pack.add(name, _text(self.work.root(name)), self.work.folder if pictured else None)
        for n in sorted(self.changed):
            self.pack.add(f"{n}.ymap", meta.to_xml(self.work.maps[n]))
        if self.archetypes:
            t = self.pack.name
            self.pack.add(f"{t}.ytyp", meta.to_xml(meta.new("CMapTypes", name=t, archetypes=self.archetypes)))
            self.pack.ityps.append(t)


# ---- proof ---------------------------------------------------------------------------------------------------------------------------

class Written:
    """A place as it is with the files of a resource in it, read again from what was written."""

    def __init__(self, site: Site, stream: Path, inner: Tree | None = None):
        self.site, self.inner = site, inner
        self.own = {f.name.lower(): f for f in Path(stream).iterdir() if f.is_file()}
        self.seen = Tree(self.surfaces())
        self.solid = {n: Tree((t, n) for t in skin(self.own.get(f"{n}.ybn", f)) if site.here(t)) for n, f in site.collision.items()}
        self.base = twins.newest([n for n in self.solid if "@" not in n])

    def surfaces(self):
        folder = self.site.work.folder / "back"
        for p in self.site.pieces:
            key = (f"{p.own}.ydr" if p.own else p.file_name).lower()
            if p.gone:
                continue
            if key not in self.own:
                yield from ((t, p.model) for t, opaque in self.site.surfaces(p) if opaque)
                continue
            quick, dest = drawn.load(self.own[key]) if key.endswith(".ydr") else None, folder / f"{key}.xml"
            if quick is None and not dest.is_file():
                rage.to_xml(self.own[key], dest)
            for t, opaque in quick.surfaces() if quick else cutmodel.surfaces(ET.parse(dest).getroot(), None if p.own else p.only):
                if opaque:
                    yield tuple(p.world(c) for c in t), p.model

    def floor(self, p, most: float = 3.0) -> float | None:
        """Height of the highest solid surface below a point."""
        found = [h for t in (*(self.solid[n] for n in self.base), self.inner) if t and (h := t.first(p, (0.0, 0.0, -1.0), most))]
        return p[2] - min(h.distance for h in found) if found else None

    def maps(self) -> dict[str, dict]:
        return {n: meta.load(self.own.get(f"{n}.ymap", f)) for n, f in self.site.maps().items()}


def _through(tree: Tree, h: Hole) -> list:
    """What is met on straight ways through an opening."""
    f, out = h.frame, []
    for i in range(5):
        for k in range(6):
            x, z = (h.width / 2 - 0.06) * (i / 2 - 1), 0.12 + (h.height - 0.2) * k / 5
            out += tree.all(f.world(x, 0.35, z), geo.scale(f.out, -1), 0.35 + h.depth)
    return out


def interior_of(stream: Path, name: str, ground: list = ()) -> tuple[Tree, Tree]:
    """(collision, walls without the doors) of an interior of a resource, where its ymap places it in the world. `ground` are triangles that
    carry somebody too."""
    files = [f for f in Path(stream).iterdir() if f.is_file()]
    h = meta.name_hash(name)
    a = next(a for f in files if f.suffix == ".ytyp" for a in meta.load(f)["archetypes"] if a["_type"] == "CMloArchetypeDef" and meta.name_hash(a["name"]) == h)
    e = next(e for f in files if f.suffix == ".ymap" for e in meta.load(f)["entities"] if e["_type"] == "CMloInstanceDef" and meta.name_hash(e["archetypeName"]) == h)
    turn = geo.world(e["rotation"], mlo=True)

    def world(t):
        return tuple(geo.add(e["position"], geo.rotate(turn, p)) for p in t)
    own = {meta.name_hash(f.stem): f for f in files if f.suffix == ".ydr"}
    shells = {h, meta.name_hash(a["physicsDictionary"])}
    walls = drawn.placed(a, lambda x: drawn.load(f) if (f := own.get(meta.name_hash(x["archetypeName"]))) else None, doors=False)
    solid = (world(t) for f in files if f.suffix == ".ybn" and meta.name_hash(f.stem) in shells for t in skin(f))
    return Tree((t, name) for t in (*solid, *ground)), \
        Tree((world(t), name) for t, opaque in walls if opaque)


def verify(site: Site, holes: list[Hole], stream: Path, inner: Tree | None = None, volumes: list = (), lined: Tree | None = None) -> dict:
    """{what was tested: "ok" or what is wrong}. Of the interior behind the holes, in the world: `inner` is its collision, `lined` its walls."""
    w = Written(site, stream, inner)
    tests: dict[str, Callable] = {
        "nothing_in_sight": lambda h: [f"{hit.what} is still in the way" for hit in _through(w.seen, h)],
        "nothing_solid": lambda h: [f"{n}.ybn is still solid in it" for n, tree in w.solid.items() if _through(tree, h)],
        "sides_closed": lambda h: _sides(w, h, lined),
        "floor_without_a_step": lambda h: _walk(w, h) if h.door and inner else []}
    proof = {}
    for what, test in tests.items():
        wrong = [f"opening {i}: {text}" if len(holes) > 1 else text for i, h in enumerate(holes, 1) for text in dict.fromkeys(test(h))]
        proof[what] = "; ".join(wrong)[:400] or "ok"
    blind = [n for n, m in w.maps().items() if any(occluders.found(m, [*(h.job().volume for h in holes), *volumes]))]
    proof["no_occluder"] = "; ".join(f"{n} still hides what is behind it" for n in blind) or "ok"
    lost = [f"{n} is not changed in {', '.join(o)}" for kind in ("ymap", "ybn") for n, o in
            twins.missing(kind, [f.split(".")[0] for f in w.own if f.endswith(f".{kind}")]).items()]
    proof["every_copy"] = "; ".join(lost)[:400] or "ok"
    return proof


def _sides(w: Written, h: Hole, lined: Tree | None) -> list[str]:
    """Looks from the hole at its sides, from the surface of the wall to where the interior begins: is a face everywhere, or does one see
    into the wall?"""
    f, out, wide, tall = h.frame, [], h.width / 2, h.height
    # (name, direction, how far it is, [(a place beside the hole, the place in the hole that looks at it)])
    looks = [(name, geo.scale(f.right, s), wide, [((s * (wide + 0.03), z * tall), (0.0, z * tall)) for z in (0.2, 0.5, 0.8)])
             for name, s in (("left side", -1), ("right side", 1))]
    looks.append(("top", (0.0, 0.0, 1.0), tall / 2, [((x * wide, tall + 0.03), (x * wide, tall / 2)) for x in (-0.6, 0.0, 0.6)]))
    for name, way, far, spots in looks:
        gaps = 0
        for (x, z), middle in spots:
            wall = w.seen.first(f.world(x, 0.5, z), geo.scale(f.out, -1), 0.5 + h.back)
            front = 0.5 - wall.distance if wall else -h.back
            for k in range(1, 9) if front + h.back > 0.03 else ():
                at = f.world(middle[0], front - (front + h.back) * k / 9, middle[1])
                gaps += not any(geo.dot(hit.normal, way) < 0 for tree in (w.seen, lined) if tree for hit in tree.all(at, way, far + 0.06))
        if gaps > 2:
            out.append(f"the {name} of the hole is open, one sees into the wall")
    return out


def _walk(w: Written, h: Hole) -> list[str]:
    """Steps from the street into the room: a floor everywhere, and never higher than a foot lifts?"""
    last = None
    for k in range(32):
        y = 0.9 - k * 0.07
        z, where = w.floor(h.frame.world(0, y, 1.0)), f"{abs(y):.2f} m {'before' if y > 0 else 'behind'} the wall"
        if z is None:
            return [f"no floor {where}"]
        if last is not None and abs(z - last) > STEP:
            return [f"a step of {abs(z - last):.2f} m {where}"]
        last = z
    return []


def refuse_interior(site: Site, volumes: list) -> None:
    """An interior of the game in the way cannot be cut: the two would show through each other."""
    for r in site.interiors:
        box = place._boxes(place._home())["ybn"].get(r["interior"].lower())
        if not box:
            continue
        lo, hi = geo.world_box(box[:3], box[3:], r["at"], r["turn"])
        if any(all(a[i] < hi[i] - 0.3 and b[i] > lo[i] + 0.3 for i in range(3)) for a, b in (v.box() for v in volumes)):
            raise ForgeError(f"behind this wall lies an interior of the game already: {r['interior']}",
                             "choose: 1. another wall. 2. change the one that is there with `map edit`. 3. a room somewhere else: --instance",
                             next=f"fivemforge vanilla at {' '.join(f'{c:g}' for c in r['at'])}")

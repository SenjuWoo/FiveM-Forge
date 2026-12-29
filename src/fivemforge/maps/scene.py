"""map view --world: a resource where it stands in the city, with the buildings of the installed game around it.

    render("resources/abc_shop", "pictures")      # outside, at the door, through it, from inside to the street, from far away

A file the resource streams takes the place of the one of the game, as it does on a server, so an opening in a wall is one in the picture
too, and what was forgotten shows.
"""
from __future__ import annotations

import copy
import math
import shutil
import tempfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import blend, pictures, place, rage, vanilla
from ..util import ForgeError, load_json
from . import carve, check, geo, meta, models, twins, view
from .package import RECORD
from .site import NEAR, _every, dictionary

MOST = 160       # different models in a picture
AWAY = 45.0      # metres around the resource that are drawn
FAR = 60.0       # and of large buildings, for the picture from afar
TALL = 12.0
SHARP = 512      # pixels of the longer side of a texture of the city; what the resource brings itself keeps all of it


class Scene:
    """What stands around a point: rows of (model, position, turn, scale) in the world, and the file of every model."""

    def __init__(self, resource, at, radius: float):
        self.at, self.rows, self.files, self.books = tuple(at), [], {}, set()
        self.found = check.files(resource) if resource else {}
        self.own = {meta.name_hash(n): (n, f) for n, f in self.found.get("ydr", {}).items()}
        self.names = {h: n for h, (n, _) in self.own.items()}
        self.radius = radius
        self.swing: dict[int, tuple] = {}  # number of a row: how the door stands when it is open
        self._game()
        if resource:
            self._resource()

    def _near(self, e: dict, d: dict | None, turn) -> bool:
        if d is None:
            return math.dist(e["position"][:2], self.at[:2]) < self.radius
        lo, hi = geo.world_box(d["lo"], d["hi"], e["position"], turn, e["scaleXY"], e["scaleZ"])
        away = math.hypot(*(max(lo[i] - self.at[i], self.at[i] - hi[i], 0.0) for i in (0, 1)))
        return away < (FAR + self.radius if hi[2] - lo[2] > TALL else self.radius)

    def _add(self, e: dict, spot, turn) -> None:
        name = self.names.get(meta.name_hash(e["archetypeName"])) or (models.find(e["archetypeName"]) or {"name": e["archetypeName"]})["name"]
        self.rows.append((name, spot, turn, (e["scaleXY"], e["scaleZ"])))

    def _game(self) -> None:
        r, (x, y, z) = self.radius + FAR, self.at
        names = twins.newest(_every("ymap", (x - r, y - r, z - 200), (x + r, y + r, z + 400)))
        mine = self.found.get("ymap", {})
        for n, m in place._maps(names).items():
            for e in (meta.load(mine[n]) if n in mine else m)["entities"]:
                turn = geo.world(e["rotation"])
                if e["lodLevel"] in NEAR and e["_type"] != "CMloInstanceDef" and self._near(e, models.find(e["archetypeName"]), turn):
                    self._add(e, e["position"], turn)

    def _resource(self) -> None:
        inside = {meta.name_hash(a["name"]): a for a in view.interiors(self.found)}
        boxes = {meta.name_hash(a["name"]): (a["bbMin"], a["bbMax"]) for f in self.found.get("ytyp", {}).values() for a in meta.load(f)["archetypes"]}
        for n, f in self.found.get("ymap", {}).items():
            if models.vanilla("ymap", n):
                continue
            for e in meta.load(f, self.names)["entities"]:
                if e["_type"] != "CMloInstanceDef":
                    self._add(e, e["position"], geo.world(e["rotation"]))
                elif a := inside.get(meta.name_hash(e["archetypeName"])):
                    leaves = {i: p for p in a["portals"] for i in p["attachedObjects"]}
                    for i, x in enumerate(a["entities"]):
                        if i in leaves and (way := _swing(x, a["rooms"][leaves[i]["roomFrom"] or leaves[i]["roomTo"]], boxes)):
                            self.swing[len(self.rows)] = geo.mul(e["rotation"], way)
                        self._add(x, geo.add(e["position"], geo.rotate(e["rotation"], x["position"])), geo.mul(e["rotation"], geo.world(x["rotation"])))

    def collect(self, folder: Path, textures: Path) -> dict:
        """Converts what the picture needs. {model: None when its file is there, or its box}"""
        sizes: dict[str, float] = {}
        for n, p, *_ in self.rows:
            d = models.find(n)
            big = max(b - a for a, b in zip(d["lo"], d["hi"])) if d else 1.0
            sizes[n] = min(sizes.get(n, 1e9), math.dist(p, self.at) / (1 + big))
        wanted, jobs, books, dictionaries = {}, [], set(), {}
        for n in sorted(sizes, key=sizes.get):
            h = meta.name_hash(n)
            d = models.find(n)
            if h in self.own and not check.escrowed(self.own[h][1]):
                wanted[n] = None
                jobs.append((n, self.own[h][1]))
                continue
            if d:
                wanted[n] = [list(d["lo"]), list(d["hi"])]
            if not d or len(jobs) >= MOST:
                continue
            row = vanilla.archetype(n) or {"txd": ""}
            hit = vanilla.file(n, "ydr") or vanilla.file(n, "yft")
            if not hit and (book := dictionary(n)):
                hit = vanilla.file(book, "ydd")
                dictionaries.setdefault(book, []).append(n)
            if hit:
                self.files[n] = hit["at"]
                jobs.append((n, None))
                if t := vanilla.file(row["txd"] or "", "ytd"):
                    books.add(t["at"])
        got = place.fetch(sorted({*self.files.values(), *books}))

        def convert(job):
            n, f = job
            f = f or got.get(self.files[n])
            if f is None:
                return
            if ".ydd" in f.name:
                rage.to_xml(f, folder / "books" / n / f"{n}.ydd.xml")
                item = next((i for i in ET.parse(folder / "books" / n / f"{n}.ydd.xml").getroot().findall("Item")
                             if (i.findtext("Name") or "").lower().split(".#")[0] == n.lower()), None)
                if item is None:
                    return
                item = copy.copy(item)
                item.tag = "Drawable"
                ET.ElementTree(item).write(folder / f"{n}.ydr.xml", encoding="utf-8")
            else:
                rage.to_xml(f, folder / f"{n}.{'yft' if '.yft' in f.name else 'ydr'}.xml")
            wanted[n] = None
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(convert, jobs))
            mine = [f for f in self.found.get("ytd", {}).values() if f.suffix != ".xml" and not check.escrowed(f)]
            list(pool.map(lambda f: rage.to_xml(f, textures / f"{f.stem}.ytd.xml"), [*mine, *(got[b] for b in books if b in got)]))
            list(pool.map(lambda f: rage.to_xml(f, textures / f"{f.stem}.ytd.xml"), place.more_books(folder, textures)))
        keep = {f.stem for f in self.found.get("ytd", {}).values()} | {n for n, f in jobs if f}
        for d in folder.rglob("*.dds"):
            if d.parent.name not in keep:
                lighter(d)
        for d in sorted(folder.rglob("*.dds")):
            if textures not in d.parents and not (textures / d.name).exists():
                shutil.copyfile(d, textures / d.name)
        return wanted


def lighter(dds: Path, most: int = SHARP) -> None:
    """Takes the largest sizes out of a texture: a street of the game with all of them needs more than five gigabytes in Blender."""
    data = dds.read_bytes()
    high, wide, mips = (int.from_bytes(data[i:i + 4], "little") for i in (12, 16, 28))
    form, start = data[84:88], 128
    if form == b"DX10":
        form, start = int.from_bytes(data[128:132], "little"), 148
    block = 8 if form in (b"DXT1", b"ATI1", b"BC4U", 71, 72, 80) else 16 if form in (b"DXT3", b"DXT5", b"ATI2", b"BC5U", 74, 75, 77, 78, 83, 98, 99) else 0
    if data[:4] != b"DDS " or not block:
        return
    size, more = [wide, high], 0
    while max(size) > most and more + 1 < mips:
        start += ((size[0] + 3) // 4) * ((size[1] + 3) // 4) * block
        size, more = [max(1, s // 2) for s in size], more + 1
    if more:
        head = bytearray(data[:148 if data[84:88] == b"DX10" else 128])
        for at, value in ((12, size[1]), (16, size[0]), (20, ((size[0] + 3) // 4) * ((size[1] + 3) // 4) * block), (28, mips - more)):
            head[at:at + 4] = value.to_bytes(4, "little")
        dds.write_bytes(bytes(head) + data[start:])


def _swing(e: dict, room: dict, boxes: dict) -> tuple | None:
    """How a door of an interior stands when it is open: turned about its hinge, into the room."""
    d, turn = models.find(e["archetypeName"]), geo.world(e["rotation"])
    box = boxes.get(meta.name_hash(e["archetypeName"])) or d and (d["lo"], d["hi"])
    if not box or box[1][2] - box[0][2] < 1.5:
        return None
    middle, inside = (geo.scale(geo.add(a, b), 0.5) for a, b in (box, (room["bbMin"], room["bbMax"])))
    ways = [geo.mul(turn, geo.from_euler(0, 0, by)) for by in (82, -82)]
    return min(ways, key=lambda q: math.dist(geo.add(e["position"], geo.rotate(q, middle))[:2], inside[:2]))


def doorways(found: dict) -> list[tuple[carve.Frame, float, float, dict]]:
    """[(place, width, height, interior)] of every opening of an interior that leads outside, the ones to walk through first."""
    out = []
    inside = {meta.name_hash(a["name"]): a for a in view.interiors(found)}
    for f in found.get("ymap", {}).values():
        for e in meta.load(f)["entities"]:
            a = inside.get(meta.name_hash(e["archetypeName"])) if e["_type"] == "CMloInstanceDef" else None
            for p in a["portals"] if a else ():
                if 0 not in (p["roomFrom"], p["roomTo"]) or len(p["corners"]) != 4:
                    continue
                room = a["rooms"][p["roomFrom"] or p["roomTo"]]
                c = [geo.add(e["position"], geo.rotate(e["rotation"], q[:3])) for q in p["corners"]]
                lo, hi = geo.bounds(c)
                n = geo.unit(geo.normal(c[:3]))
                middle = geo.add(e["position"], geo.rotate(e["rotation"], geo.scale(geo.add(room["bbMin"], room["bbMax"]), 0.5)))
                foot = tuple((lo[i] + hi[i]) / 2 for i in (0, 1))
                if abs(n[2]) > 0.5:
                    continue
                if geo.dot(n, geo.sub((*foot, middle[2]), middle)) < 0:
                    n = geo.scale(n, -1)
                floor = e["position"][2] + room["bbMin"][2]
                f = carve.Frame((*foot, lo[2]), math.degrees(math.atan2(-n[0], n[1])))
                far = [f.local(geo.add(e["position"], geo.rotate(e["rotation"], (x, y, 0.0)))) for x in (room["bbMin"][0], room["bbMax"][0])
                       for y in (room["bbMin"][1], room["bbMax"][1])]
                out.append((f, math.dist(lo[:2], hi[:2]), hi[2] - lo[2],
                            {"floor": floor, "deep": -min(p[1] for p in far), "sides": (min(p[0] for p in far), max(p[0] for p in far)), "name": a["name"], "walk": lo[2] - floor < 0.3}))
    return sorted(out, key=lambda r: not r[3]["walk"])


def cameras(f: carve.Frame, about: dict) -> list[dict]:
    """The looks at a doorway, in the world."""
    up = about["floor"] - f.foot[2]
    back = min(about["deep"] - 0.3, 9.0)
    left = max(-0.7, about["sides"][0] + 0.4)

    def shot(name, eye, target, fov, **more):
        return {"name": name, "eye": f.world(*eye), "target": f.world(*target), "fov": fov, **more}
    return [{"name": "outside", "target": f.world(0, 0.4, up + 1.4), "fov": 65,
             "eyes": [f.world(x, y, up + z) for y, z in ((8.0, 1.9), (6.0, 1.9), (4.5, 1.8), (9.0, 3.5)) for x in (2.6, -2.6, 0.6)]},
            shot("at_the_door", (0.3, 2.6, up + 1.65), (0, -2.0, up + 1.3), 72, sky=0.6, exposure=0.5),
            shot("through_the_door", (0.15, 1.9, up + 1.65), (0, -3.0, up + 1.2), 74, sky=0.6, exposure=0.5, open=True),
            shot("inside", (0.1, -0.95, up + 1.65), (-0.6, -back, up + 1.1), 85, sky=0.35, exposure=0.6, open=True),
            shot("to_the_street", (left, -back, up + 1.65), (0, 0.5, up + 1.35), 78, sky=0.5, exposure=0.4, open=True),
            {"name": "far_away", "target": f.world(0, 0.4, up + 1.3), "fov": 40,
             "eyes": [f.world(away * math.sin(math.radians(a)), away * math.cos(math.radians(a)), up + high) for away in (42, 32, 24, 17, 12)
                      for high in (1.8, 7.0) for a in (0, 18, -18, 36, -36, 52, -52)]}]


def _views(resource, found: dict, camera, look) -> tuple[tuple, list[dict]]:
    """(place, looks at it) of a resource: from the camera somebody asked for, at its doorway, or at what `map cut` and `map place` did."""
    ways = doorways(found)
    if camera:
        if not look:
            raise ForgeError("--world with --camera needs --look too", "both in the world: --camera <x> <y> <z> --look <x> <y> <z>")
        return tuple(look), [{"name": "camera", "eye": tuple(camera), "target": tuple(look), "fov": 60, "open": True}]
    if ways:
        f, _, _, about = ways[0]
        return f.foot, cameras(f, about)
    path = Path(resource) / RECORD
    record = load_json(path) if path.is_file() else {}
    rows = [*record.get("cut", []), *record.get("place", {}).values()]
    if not rows:
        raise ForgeError(f"no doorway of an interior in {resource} leads outside, so there is no place to look from", "say where: --camera <x> <y> <z> --look <x> <y> <z>")
    f, up = carve.Frame(rows[0]["at"], rows[0]["heading"] or 0.0), min(rows[0].get("height", 1.0), 3.0) / 2

    def eyes(way, ups):
        return [f.world(away * math.sin(math.radians(a)), away * math.cos(math.radians(a)), z) for away in way for z in ups for a in (18, -18, 40, -40, 90, -90, 180)]
    return f.foot, [{"name": "near", "target": f.world(0, 0.3, up), "fov": 60, "eyes": eyes((5, 3.5), (1.7,))},
                    {"name": "outside", "target": f.world(0, 0.3, up), "fov": 60, "eyes": eyes((11, 8), (1.9, 5.0))},
                    {"name": "far_away", "target": f.world(0, 0.4, up), "fov": 40, "eyes": eyes((42, 30, 20), (1.8, 9.0))}]


def render(resource, out, *, at=None, shots: list[dict] | None = None, camera=None, look=None, radius: float | None = None, size: int = 960, force: bool = False,
           marks: list | None = None) -> dict:
    """Pictures of a resource where it stands. `shots` are cameras in the world, else those at its doorway; `marks` are frames drawn in red."""
    if not vanilla.ready():
        raise ForgeError("the city around it comes out of your game, which is not indexed yet", "about a minute, once; the game is only read",
                         next="fivemforge vanilla index")
    found = check.files(resource) if resource else {}
    if shots is None:
        at, shots = _views(resource, found, camera, look)
    folder = pictures.folder(out, [s["name"] for s in shots], force)
    scene = Scene(resource, at, radius or AWAY)
    with tempfile.TemporaryDirectory(prefix="forge-scene-") as td:
        tmp = Path(td)
        textures = tmp / "textures"
        textures.mkdir()
        wanted = scene.collect(tmp, textures)
        rows = [(n, geo.sub(p, at), q, s) for n, p, q, s in scene.rows if n in wanted]
        for i, box in enumerate(marks or ()):
            wanted[f"mark_{i}"] = {"points": [list(geo.sub(p, at)) for p in box["points"]], "faces": box["faces"], "colour": [0.9, 0.04, 0.02]}
            rows.append((f"mark_{i}", (0.0, 0.0, 0.0), geo.IDENTITY, (1.0, 1.0)))
        shots = [{**s, "target": list(geo.sub(s["target"], at)), **({"eyes": [list(geo.sub(e, at)) for e in s["eyes"]]} if "eyes" in s else
                                                                    {"eye": list(geo.sub(s["eye"], at))})} for s in shots]
        number = {old: new for new, old in enumerate(i for i, r in enumerate(scene.rows) if r[0] in wanted)}
        swing = {number[i]: list(q) for i, q in scene.swing.items() if i in number}
        blocks = {i for s in shots if "eye" in s for i in view.around(s["eye"], [(n, p, q, *s2) for n, p, q, s2 in rows], wanted)}
        r = blend.run("map_render.py", {
            "folder": str(tmp), "textures": str(textures), "models": wanted, "rooms": [], "levels": [], "frame": None, "around": False, "outside": False,
            "out": str(folder), "width": size, "height": round(size * 0.62), "cameras": shots,
            "swing": {str(i - sum(b < i for b in blocks)): q for i, q in swing.items() if i not in blocks},
            "entities": [(n, list(p), list(q), list(s)) for i, (n, p, q, s) in enumerate(rows) if i not in blocks]})
    for shot in r["pictures"]:
        pictures.sign(shot["file"])
    boxes = sorted(n for n, v in wanted.items() if isinstance(v, list))
    return {"pictures": [s["file"] for s in r["pictures"]], "models": sum(v is None for v in wanted.values()),
            **({"drawn_as_boxes": boxes[:12]} if boxes else {}), **({"warning": f"one colour only: {', '.join(r['blank'])}"} if r.get("blank") else {}),
            **({"grey": f"without their texture: {', '.join(r['missing_textures'][:6])}"} if r.get("missing_textures") else {})}


def on_the_wall(holes: list, picture, force: bool = False) -> str:
    """One picture of the wall as it is now, with a red frame where each opening goes."""
    picture = pictures.place(picture, "wall.png", force)
    f, tall = holes[0].frame, holes[0].height
    shot = {"name": picture.stem, "eye": f.world(1.8, 6.5, 1.9), "target": f.world(0, 0, tall * 0.55), "fov": 68}
    with tempfile.TemporaryDirectory(prefix="forge-wall-") as td:
        done = render(None, td, at=f.foot, shots=[shot], radius=22.0, marks=[outline(h.frame, h.width, h.height) for h in holes])
        shutil.copyfile(done["pictures"][0], picture)
    return str(picture)


def outline(f: carve.Frame, width: float, height: float, thick: float = 0.06, off: float = 0.03) -> dict:
    """The edge of an opening as a red frame before the wall, for the picture that asks: is this the right place?"""
    points, faces = [], []
    w, h, t = width / 2, height, thick
    for x0, x1, z0, z1 in ((-w - t, -w, 0, h + t), (w, w + t, 0, h + t), (-w, w, h, h + t), (-w, w, 0, t)):
        for y in (off, off + 0.03):
            k = len(points)
            points += [f.world(x0, y, z0), f.world(x1, y, z0), f.world(x1, y, z1), f.world(x0, y, z1)]
            faces.append([k, k + 1, k + 2, k + 3])
    return {"points": points, "faces": faces}

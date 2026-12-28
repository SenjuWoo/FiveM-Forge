"""What the installed game has at a place: objects with their map files, the ground, and where there is free room below it.

    at(-52.0, -1294.0, 29.0, radius=20, words="door")   # {"objects", "ground", "free_below", "files"}

The game ships its own index: gta5_cache_y.dat, and one more per pack, hold the box of every placement map and collision file. So only the
few files that touch the place are taken out of the archives. They stay in the cache of this PC; the game folder is only read.
"""

from __future__ import annotations

import math
import re
import shutil
import struct
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from . import blend, pictures, rage, vanilla
from .maps import bounds, check as mapcheck, geo, meta, models
from .maps.canvas import Canvas
from .server import scope
from .util import ForgeError, fitting, joaat, load_json, save_json, write_bytes

MAP_ROW, BOUNDS_ROW = 64, 32  # bytes of one entry of fwMapDataStore and BoundsStore
LATER = ("apa_", "hei_")  # prefix of the newer copy of a map file, which is the one FiveM loads
BOTTOM = -190.0  # below this players die


# ---- the index of the game ---------------------------------------------------------------------------------------------------------------


def read_cache(data: bytes) -> tuple[dict, dict]:
    """({hash of a ymap: [box of its entities]}, {hash of a ybn: [box]}) of a *_cache_y.dat, version 46."""
    if not data.startswith(b"[VERSION]\n46\n"):
        raise ForgeError("this index of the game has another version", "the forge knows version 46; report it with the build of the game")
    out = {b"fwMapDataStore": {}, b"BoundsStore": {}}
    at = data.find(b"<module>\n")
    while at >= 0:
        end = data.index(b"\n", at + 9)
        name, size = data[at + 9 : end], struct.unpack_from("<I", data, end + 1)[0]
        start = end + 5
        if name in out:
            step, box = (MAP_ROW, 36) if name == b"fwMapDataStore" else (BOUNDS_ROW, 4)
            for o in range(start, start + size - step + 1, step):
                out[name][struct.unpack_from("<I", data, o)[0]] = struct.unpack_from("<6f", data, o + box)
        at = data.find(b"<module>\n", start + size)
    return out[b"fwMapDataStore"], out[b"BoundsStore"]


def _home() -> Path:
    """The folder of this version of the game: an update of the game starts a new one."""
    return vanilla._cache() / "places" / f"{joaat('|'.join(vanilla._about().get('scans', []))):08x}"


@lru_cache(maxsize=1)
def _boxes(home: Path) -> dict:
    """{"ymap": {name: box}, "ybn": {name: box}, "interiors": [name]} of the whole game, made once per version of the game."""
    stored = home / "index.json"
    if stored.is_file():
        return load_json(stored)
    for old in home.parent.glob("*"):
        shutil.rmtree(old, ignore_errors=True)
    rows = [r[0] for r in vanilla._ask("SELECT at FROM files WHERE kind = 'dat' AND name LIKE '%\\_cache\\_y' ESCAPE '\\'")]
    if not rows:
        raise ForgeError("the index of this game names no *_cache_y.dat", "read the game again", next="fivemforge vanilla index --rebuild")
    out: dict = {"ymap": {}, "ybn": {}}
    named = {k: {h: n for n, h in vanilla._ask("SELECT name, hash FROM files WHERE kind = ?", k)} for k in ("ymap", "ybn")}
    for path in fetch(sorted(rows, key=lambda at: "dlc" in at)).values():  # packs come after the base game and win
        for kind, found in zip(("ymap", "ybn"), read_cache(path.read_bytes())):
            out[kind] |= {named[kind][h]: [round(c, 2) for c in box] for h, box in found.items() if h in named[kind]}
    # the collision of an interior has its own zero: it stands where a ymap puts the interior
    out["interiors"] = [n for (n,) in vanilla._ask("SELECT name FROM archetypes WHERE kind = 'mlo'") if n]
    save_json(stored, out)
    return out


def fetch(places: list[str]) -> dict[str, Path]:
    """{path inside the game: file in the cache}. One pass per archive, only for what is not there yet."""
    game, home = vanilla.folder(), _home()
    out, todo = {}, {}
    for at in places:
        kept = home / f"{joaat(at):08x}_{at.rsplit('/', 1)[-1]}"
        out[at] = kept
        if not kept.is_file():
            parts = at.split("/")
            n = next(i for i in range(1, len(parts) + 1) if (game / "/".join(parts[:i])).is_file())
            todo.setdefault("/".join(parts[:n]), {})["/".join(parts[n:]).lower()] = kept
    with tempfile.TemporaryDirectory(prefix="forge-place-") as td:
        jobs = [
            ["rpf-get", game / archive, Path(td) / str(i), "--game", game, "--match", "|".join(sorted({p.rsplit("/", 1)[-1] for p in inner}))]
            for i, (archive, inner) in enumerate(todo.items())
        ]
        for (archive, inner), answer in zip(todo.items(), rage.batch(jobs)):
            for w in answer.get("written") or []:
                kept = inner.get(w["path"].lower())
                if kept:
                    write_bytes(kept, Path(w["file"]).read_bytes())
    return {at: p for at, p in out.items() if p.is_file()}


def more_books(folder: Path, have: Path, most: int = 24) -> list[Path]:
    """Texture dictionaries of the game with what the models in this folder (*.xml) ask for and the folder `have` (*.dds, below it) lacks.
    Much of a map lies in the parent of the dictionary its models name; the index knows where every texture is."""
    asked = {n.lower() for f in folder.glob("*.xml") for n in re.findall(r'type="Texture"[^>]*>\s*<Name>([^<]+)</Name>', f.read_text("utf-8-sig", "replace"))}
    left = asked - {d.stem.lower() for where in (have, folder) for d in where.rglob("*.dds")}
    holds: dict[str, set] = {}
    for n in left:
        for book in vanilla.dictionaries_with(n):
            holds.setdefault(book, set()).add(n)
    names = []
    while left and holds and len(names) < most:
        best = max(holds, key=lambda b: (len(holds[b] & left), -len(b), b))
        if not holds[best] & left:
            break
        left -= holds.pop(best)
        names.append(best)
    return list(_open("ytd", names).values())


def _touching(kind: str, lo, hi) -> list[str]:
    """Files whose box meets this one. A newer copy of a file takes the place of the plain one."""
    every = _boxes(_home())[kind]
    rows = [n for n, b in every.items() if all(b[i] <= hi[i] and b[i + 3] >= lo[i] for i in range(3))]
    gone = {n for n in rows for p in LATER if p + n in every or n.startswith("hei_") and "apa_" + n[4:] in every}
    return sorted(set(rows) - gone)


def _open(kind: str, names: list[str]) -> dict[str, Path]:
    places = {n: vanilla.file(n, kind) for n in names}
    found = fetch([f["at"] for f in places.values() if f])
    return {n: found[f["at"]] for n, f in places.items() if f and f["at"] in found}


# ---- what stands there -------------------------------------------------------------------------------------------------------------------


def _placed(lo, hi):
    """(ymap, entity, model or None, rotation, box in the world) of everything that the maps in this box place near to the eye."""
    solids = _boxes(_home())["ybn"]
    for name, m in _maps(_touching("ymap", lo, hi)).items():
        for e in m["entities"]:
            if e["lodLevel"] not in ("LODTYPES_DEPTH_HD", "LODTYPES_DEPTH_ORPHANHD"):
                continue
            d, room = models.find(e["archetypeName"]), e["_type"] == "CMloInstanceDef"
            turn = geo.world(e["rotation"], mlo=room)
            if room and d and d["name"] in solids:  # the archetype of an interior has no box, its collision has one
                d = {**d, "lo": solids[d["name"]][:3], "hi": solids[d["name"]][3:], "kind": "interior"}
            box = geo.world_box(d["lo"], d["hi"], e["position"], turn, e["scaleXY"], e["scaleZ"]) if d else (e["position"], e["position"])
            yield name, m["parent"], e, d, turn, box


def objects(x: float, y: float, z: float, radius: float, words: str) -> list[dict]:
    """What the maps of the game place within the radius, measured to the box of each model, the nearest first."""
    out: dict = {}
    for name, parent, e, d, turn, box in _placed((x - radius, y - radius, z - radius), (x + radius, y + radius, z + radius)):
        away = geo.length([max(a - p, p - b, 0.0) for a, p, b in zip(box[0], (x, y, z), box[1])])
        model, kind = (d["name"], d["kind"]) if d else (e["archetypeName"], "unknown")
        if away > radius or not all(w in f"{model} {kind} {name}".lower() for w in words.lower().split()):
            continue
        key = model, *(round(c, 1) for c in e["position"])
        if key in out:  # several versions of the map place it, and which one is loaded depends on the state of the game
            out[key]["ymap"] += f", {name}"
            continue
        out[key] = {
            "model": model,
            "away": round(away, 1),
            "at": [round(c, 3) for c in e["position"]],
            "heading": round(geo.heading(turn), 1),
            "size": [round((b - a) * k, 1) for a, b, k in zip(d["lo"], d["hi"], (e["scaleXY"], e["scaleXY"], e["scaleZ"]))] if d else None,
            "_shape": (d["lo"], d["hi"], e["position"], turn, e["scaleXY"], e["scaleZ"]) if d else None,
            "_box": box,
            "kind": kind,
            "ymap": name,
            "parent": (parent, e["parentIndex"]) if parent and e["parentIndex"] >= 0 else None,
        }
    return sorted(out.values(), key=lambda r: (r["kind"] != "interior", r["away"], r["model"]))


def _maps(names: list[str]) -> dict[str, dict]:
    known = models.names() | {h: n for n, h in vanilla._ask("SELECT name, hash FROM files WHERE kind = 'ymap'")}
    return {n: meta.load(p, known) for n, p in _open("ymap", names).items()}


def far_models(rows: list[dict]) -> None:
    """Replaces `parent` by the far model of an object and the ymap that holds it."""
    above = _maps(sorted({r["parent"][0].lower() for r in rows if r["parent"]}))
    for r in rows:
        name, index = r.pop("parent") or ("", 0)
        entities = above.get(name.lower(), {}).get("entities", [])
        if index < len(entities):
            far = models.find(entities[index]["archetypeName"])
            r["far"] = f"{far['name'] if far else entities[index]['archetypeName']} in {name}"


# ---- what is solid -----------------------------------------------------------------------------------------------------------------------


def _clip(points: list, axis: int, edge: float, keep: int) -> list:
    """The part of a polygon on one side of a line along x or y."""
    out = []
    for a, b in zip(points, points[1:] + points[:1]):
        ina, inb = (a[axis] - edge) * keep >= 0, (b[axis] - edge) * keep >= 0
        if ina:
            out.append(a)
        if ina != inb:
            t = (edge - a[axis]) / (b[axis] - a[axis])
            out.append(tuple(p + (q - p) * t for p, q in zip(a, b)))
    return out


def _collision(x: float, y: float, half: float):
    """(name, part, its vertices in the world) of everything solid that reaches into the square, interiors of the game included."""
    lo, hi = (x - half, y - half, -1e4), (x + half, y + half, 1e4)
    rooms = set(_boxes(_home())["interiors"])
    for name, path in _open("ybn", [n for n in _touching("ybn", lo, hi) if "@" not in n and n not in rooms]).items():
        for part in bounds.load(path)["parts"]:
            yield name, part, part.vertices
    seen = set()
    for _, _, e, d, turn, box in _placed(lo, hi):
        spot = tuple(round(c, 1) for c in e["position"])
        if e["_type"] != "CMloInstanceDef" or not d or (d["name"], spot) in seen or any(box[0][i] > hi[i] or box[1][i] < lo[i] for i in (0, 1)):
            continue
        seen.add((d["name"], spot))
        for path in _open("ybn", [d["name"]]).values():
            for part in bounds.load(path)["parts"]:
                yield d["name"], part, [tuple(a + b for a, b in zip(geo.rotate(turn, v), e["position"])) for v in part.vertices]


def _height(p: list, x: float, y: float) -> float | None:
    """Where a triangle is straight above or below a point."""
    d = (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0])
    if abs(d) < 1e-9:
        return None
    u = ((x - p[0][0]) * (p[2][1] - p[0][1]) - (y - p[0][1]) * (p[2][0] - p[0][0])) / d
    v = ((p[1][0] - p[0][0]) * (y - p[0][1]) - (p[1][1] - p[0][1]) * (x - p[0][0])) / d
    return p[0][2] + u * (p[1][2] - p[0][2]) + v * (p[2][2] - p[0][2]) if u >= 0 and v >= 0 and u + v <= 1 else None


def solid(x: float, y: float, side: float) -> tuple[list[dict], list[tuple]]:
    """(surfaces straight above and below the point, heights at which something solid is within a square of this side)."""
    half = side / 2
    ground, taken = {}, []
    for name, part, vertices in _collision(x, y, half):
        for i, j, k, s in part.triangles:
            p = [vertices[i], vertices[j], vertices[k]]
            if any(min(q[a] for q in p) > c + half or max(q[a] for q in p) < c - half for a, c in ((0, x), (1, y))):
                continue
            piece = p
            for axis, edge, keep in ((0, x - half, 1), (0, x + half, -1), (1, y - half, 1), (1, y + half, -1)):
                piece = _clip(piece, axis, edge, keep)
            if piece:
                taken.append((min(q[2] for q in piece), max(q[2] for q in piece)))
            z = _height(p, x, y)
            if z is not None:
                material = part.surfaces[s].material if s < len(part.surfaces) else ""
                ground[round(z, 2), material] = {"z": round(z, 2), "material": material, "ybn": name}
    return sorted(ground.values(), key=lambda r: -r["z"]), sorted(taken)


def gaps(taken: list[tuple], top: float, least: float = 3.0) -> list[list[float]]:
    """Free heights below `top`, the highest first."""
    out, floor = [], BOTTOM
    for a, b in taken:
        if a >= top:
            break
        if a - floor >= least:
            out.append([round(floor, 1), round(a, 1)])
        floor = max(floor, b)
    return out[::-1]


# ---- the answer --------------------------------------------------------------------------------------------------------------------------


def at(x: float, y: float, z: float | None = None, radius: float = 15.0, side: float = 10.0, words: str = "", limit: int = 20) -> dict:
    if not (abs(x) < 16000 and abs(y) < 16000 and 0 < radius <= 200 and 0 < side <= 200):
        raise ForgeError(f"{x:g}, {y:g} with a radius of {radius:g} is no place", "metres; the map ends near 8000, a radius goes up to 200")
    ground, taken = solid(x, y, side)
    roof = None
    if z is None:
        z, roof = street(x, y, ground)
    rows = objects(x, y, z, radius, words)
    shown = rows[: max(1, limit)]
    far_models(shown)
    columns = ["model", "away", "at", "heading", "size", "kind", "ymap", "far"]
    level = next((g["z"] for g in ground if g["z"] <= z + 1.0), None)
    if level is None and roof is not None:
        level = round(z, 2)  # the foot of the building: its floor has no surface of its own in the collision
    return {
        "place": [x, y, round(z, 2)],
        "ground": level,
        **({"roof": roof} if roof is not None else {}),
        "surfaces": ground[:12],
        "free_below": {"square_m": side, "heights": gaps(taken, z if level is None else level + 0.01)[:4]},
        "objects": {"columns": columns, "rows": [[r.get(c) for c in columns] for r in shown], "total": len(rows)},
    }


# ---- server overlays, building inspector, world renders and prop sheets ----------------------------------------------------------------

# parts of model names that are not a building itself: ground, roads, overlays, plants, cables, glow at night ...
_NOT_HOUSES = ("rd", "road", "land", "lnd", "ground", "grnd", "gnd", "terrain", "glue", "ov", "dec", "dcal", "flatdec", "det", "dtl", "dirt", "em", "emi", "emissive", "weed",
               "fur", "furhedge", "furgrass", "bakedfur", "grass", "wire", "xwire", "cable", "cbl", "pipe", "rail", "ladder", "lad", "lads", "flyer", "props", "clth", "cloth", "dclth", "sign",
               "light", "striplight", "met", "fnc", "fence", "water", "hedge", "tree", "foliage", "shadow", "shdw", "reflect", "slod", "lod", "frame", "additions", "detail", "qryter", "qrytrk", "cliff", "rock", "hill", "mount", "beach",
               "sand", "river", "canyon", "quarry", "coast", "sea", "bush")


def house(name: str, kind: str, size) -> bool:
    """Is this model one a person would call a building? By its measures, and by what the names of the game say."""
    if kind == "interior":
        return True
    if kind != "prop" or not size or size[2] < 3.0 or min(size[:2]) < 4.0 or size[0] * size[1] > 15000 or name.lower().startswith("prop_"):
        return False
    words = [w.strip("0123456789") for w in name.lower().split("_")]
    return not any(w == x or len(x) > 3 and w.startswith(x) or w in (x + "s", x + "y", x + "r", x + "ly", x + "al", x + "a", x + "b") for w in words for x in _NOT_HOUSES)


def street(x: float, y: float, ground: list[dict]) -> tuple[float, float | None]:
    """(height of the ground, of a roof over it or None) at a spot nobody gave a height for: the first surface from above may be a roof."""
    if not ground:
        return 0.0, None
    around = list(_placed((x - 1, y - 1, -1e4), (x + 1, y + 1, 1e4)))
    sky = [box for *_, d, _, box in around if d and d["kind"] == "interior" and all(box[0][i] <= (x, y)[i] <= box[1][i] for i in (0, 1))]
    while len(ground) > 1 and any(box[0][2] - 1 <= ground[0]["z"] <= box[1][2] + 1 and box[0][2] > ground[1]["z"] + 30 for box in sky):
        ground = ground[1:]  # a room that hangs in the sky, as the one of the film editor over the middle of the map
    top, bases = ground[0]["z"], []
    for _, _, e, d, _, box in around:
        if d and house(d["name"], d["kind"], [b - a for a, b in zip(d["lo"], d["hi"])]) and d["kind"] != "interior" \
                and all(box[0][i] <= (x, y)[i] <= box[1][i] for i in (0, 1)) and box[0][2] + 2.5 < top <= box[1][2] + 10.0:  # masts and helipads
            bases.append(box[0][2])
    if not bases:
        return top, None
    foot = min(bases)
    below = [g["z"] for g in ground if foot - 1.0 <= g["z"] < top - 2.2]  # houses reach into the ground, tunnels lie below them
    if below:
        return min(below), top
    level = level_around(x, y)
    if level is not None and top < level + 2.5:
        return top, None  # nothing under it and as low as the streets around: a yard within the outline of a house
    return round(max(foot, foot if level is None or level > top - 2.5 else level), 2), top


def level_around(x: float, y: float) -> float | None:
    """Where the ground lies around a spot: a quarter of the places on two rings around it are lower, for the others may be roofs."""
    spots = [(x + r * math.cos(k * math.pi / 4), y + r * math.sin(k * math.pi / 4)) for r in (30, 60) for k in range(8)]
    tops: dict[int, float] = {}
    for _, part, vertices in _collision(x, y, 61):
        for i, j, k, _s in part.triangles:
            p = [vertices[i], vertices[j], vertices[k]]
            (ax, bx), (ay, by) = ((min(q[a] for q in p), max(q[a] for q in p)) for a in (0, 1))
            for n, (u, v) in enumerate(spots):
                if ax <= u <= bx and ay <= v <= by and (z := _height(p, u, v)) is not None and z > tops.get(n, -1e9):
                    tops[n] = z
    return sorted(tops.values())[len(tops) // 4] if tops else None


def server_objects(server_path, x: float, y: float, z: float, radius: float) -> dict:
    """Custom map entities and interiors from a server or resources folder that overlap (x +/- radius, y +/- radius)."""
    lo, hi = (x - radius, y - radius, -1e4), (x + radius, y + radius, 1e4)
    interiors, entities = [], []
    for res in scope.of(server_path).resources:
        if not (res.path / "stream").is_dir():
            continue
        raw = mapcheck.files(res.path)
        if not (raw.get("ymap") or raw.get("ytyp")):
            continue
        loaded = mapcheck.load(raw, res.path)
        encrypted = (res.path / ".fxap").is_file()
        mlos = {meta.name_hash(a["name"]): a for _, m in loaded.types.values() for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"}
        for _, m in loaded.maps.values():
            for e in m["entities"]:
                pos, h = e["position"], meta.name_hash(e["archetypeName"])
                if e["_type"] == "CMloInstanceDef" and h in mlos:
                    mlo, turn = mlos[h], geo.world(e["rotation"], mlo=True)
                    points = [pt for r in mlo["rooms"][1:] or mlo["rooms"] for pt in (r["bbMin"], r["bbMax"])]
                    inner = geo.bounds(points) if points else ((0, 0, 0), (0, 0, 0))
                    blo, bhi = geo.world_box(*inner, pos, turn)
                    if all(blo[i] <= hi[i] and bhi[i] >= lo[i] for i in (0, 1)):
                        interiors.append({
                            "resource": res.name,
                            "interior": mlo["name"],
                            "at": [round(c, 2) for c in pos],
                            "heading": round(geo.heading(turn), 1),
                            "rooms": [r["name"] for r in mlo["rooms"][1:]],
                            "box": [[round(c, 1) for c in blo], [round(c, 1) for c in bhi]],
                            "size": [round(bhi[i] - blo[i], 1) for i in range(3)],
                            "encrypted": encrypted,
                            "_shape": (*inner, pos, turn),
                        })
                elif e["_type"] != "CMloInstanceDef" and all(lo[i] - 5 <= pos[i] <= hi[i] + 5 for i in (0, 1)) and abs(pos[2] - z) <= max(radius * 2, 60):
                    entities.append({"resource": res.name, "model": e["archetypeName"], "at": [round(c, 2) for c in pos]})
    return {"interiors": interiors, "entities": entities}


def _ybn_for(lo, hi, model_name: str = "") -> list[str]:
    """Collision files of the place: those with the model's name, else those of its block (hw1_23_build1: hw1_23_...).
    `hi@` and `ma@` files are the high- and medium-detail collision of the same area and belong beside the base file."""
    rows, low = _touching("ybn", lo, hi), model_name.lower()

    def plain(n: str) -> str:
        s = n.lower().removeprefix("hei_")
        return s.split("@", 1)[-1]

    exact = [n for n in rows if low and low in plain(n)]
    block = "_".join(low.removeprefix("hei_").split("_")[:2])
    return (exact or [n for n in rows if block and plain(n).startswith(block)] or rows)[:6]


def _occluders_for(lo, hi) -> list[str]:
    return [n for n in _touching("ymap", lo, hi) if "_occl_" in n.lower() or n.lower().startswith("occl_")][:8]


def _spot(x: float, y: float, radius: float, most: float) -> None:
    if not (abs(x) < 16000 and abs(y) < 16000 and 0 < radius <= most):
        raise ForgeError(f"{x:g}, {y:g} with a radius of {radius:g} is no place", f"metres; the map ends near 8000, a radius goes up to {most:g} here")


def _heights(x: float, y: float, z: float | None, radius: float) -> tuple[float, float, float | None, list]:
    """(z, ground at or below it, roof when z was not given and one is above, what is solid there)."""
    ground, taken = solid(x, y, min(radius, 30.0))
    roof = None
    if z is None:
        z, roof = street(x, y, ground)
        return z, z, roof, taken
    return z, next((g["z"] for g in ground if g["z"] <= z + 1.0), z), roof, taken


def building(x: float, y: float, z: float | None = None, radius: float | None = None, server=None, full: bool = False) -> dict:
    """Inspect buildings at (x, y, z): owning ymap/LOD/collision/occluders, merged-block warnings, and starter MLO envelope."""
    radius = 35.0 if radius is None else radius
    _spot(x, y, radius, 200)
    z, level, roof, taken = _heights(x, y, z, radius)
    rows = [r for r in objects(x, y, z, radius, "") if house(r["model"], r["kind"], r["size"])]
    rows.sort(key=lambda r: (r["kind"] != "interior", r["away"], -(r["size"][0] * r["size"][1])))
    found: list[dict] = []
    for r in rows:  # an older copy and a layer of details have the place and the size of the building
        twin = next((o for o in found if o["kind"] == r["kind"] and max(abs(a - b) for a, b in zip([*o["at"], *o["size"]], [*r["at"], *r["size"]])) < 1.5), None)
        if twin:
            twin.setdefault("with", []).append(r["model"])
        else:
            found.append(r)
    shown = found if full else found[:5]
    far_models(shown)
    out_buildings = []
    for r in shown:
        size, (lo, hi) = r["size"], r["_box"]
        merged = r["kind"] != "interior" and (max(size[:2]) >= 40.0 or size[0] * size[1] >= 1000.0)
        entry = {k: r[k] for k in ("model", "kind", "away", "at", "heading", "size", "ymap", "far", "with") if r.get(k)} | {"away": r["away"], "heading": r["heading"]}
        entry |= {"ybn": [r["model"]] if r["kind"] == "interior" else _ybn_for(lo, hi, r["model"]), "occluders": _occluders_for(lo, hi)}
        if r["kind"] != "interior":
            middle = geo.scale(geo.add(lo, hi), 0.5)
            entry["merged_block"] = merged
            entry["interior_fit"] = {
                "at": [round(middle[0], 2), round(middle[1], 2), round(level, 2)],
                "heading": r["heading"],
                "max_size": [round(max(c - less, least), 1) for c, less, least in zip(size, (0.8, 0.8, 0.4), (1.0, 1.0, 2.2))],
            }
        if merged:
            entry["merged_warning"] = f"{size[0]:.0f} x {size[1]:.0f} m: likely one mesh for several houses, hiding it takes the neighbours away too"
        out_buildings.append(entry)
    n = len(out_buildings) if full else fitting(out_buildings, None, 5, 5500)
    result: dict = {
        "place": [x, y, round(z, 2)],
        "ground": round(level, 2),
        **({"roof": roof} if roof is not None else {}),
        "free_below": gaps(taken, level + 0.01)[:4],
        "buildings": out_buildings[:n],
        "total_buildings": len(found),
    }
    if any(b.get("merged_block") for b in out_buildings[:n]):
        result["merged_blocks"] = "cut a copy of the mesh with `asset script`, or build below ground with `free_below` and an entrance"
    if not found:
        result["note"] = "no building within the radius; `vanilla at` lists every object"
    if len(found) > n:
        result["not_shown"] = f"{len(found) - n} more: --full, or a smaller --radius"
    if server:
        srv = server_objects(server, x, y, z, radius)
        if srv["interiors"]:
            result["server_interiors"] = [_shown(m) for m in srv["interiors"][: None if full else 8]]
        if srv["entities"]:
            result["server_entities"] = len(srv["entities"])
    return result


def _shown(mlo: dict) -> dict:
    """An interior of the server without what only the pictures need."""
    rooms = mlo["rooms"]
    return {k: v for k, v in mlo.items() if k[0] != "_"} | {"rooms": rooms if len(rooms) <= 8 else [*rooms[:8], f"{len(rooms) - 8} more"]}


VIEWS = ("street_south", "street_north", "street_west", "street_east", "overview_sw", "top_ortho")


def _site_plan(out_path: Path, x: float, y: float, z: float, radius: float, items: list[dict], server_mlos: list[dict]) -> str:
    """Draw a north-up site plan PNG with grid, building footprints, server MLO overlays and target crosshair."""
    from .maps.plan import Sheet

    size = 1100
    c = Canvas(size, size, (248, 249, 251))
    pad = radius * 1.1
    s = Sheet(c, 50, 50, size - 100, size - 100, (x - pad, y - pad), (x + pad, y + pad))
    # Pass 1: fills of the footprints, the largest first, then the grid, then their edges
    sized = [r for r in items if r.get("size") and max(r["size"][0], r["size"][1]) >= 2.0]
    sized.sort(key=lambda r: -(r["size"][0] * r["size"][1]))
    sized = [r for r in sized if r["size"][0] * r["size"][1] <= 15000 and (house(r["model"], r["kind"], r["size"]) or max(r["size"][:2]) <= 12)]  # not the ground

    def footprint(shape):
        lo, hi, pos, turn, *grown = shape
        k = grown[0] if grown else 1.0
        return (lo[0] * k, lo[1] * k, 0), (hi[0] * k, hi[1] * k, 0), pos, turn
    kinds = [(r, (210, 224, 242), (46, 94, 168), 2) if r["kind"] == "interior" else (r, (228, 232, 238), (78, 86, 98), 2) for r in sized]
    kinds += [(m, (245, 212, 236), (186, 46, 138), 3) for m in server_mlos]
    for r, fill, _, _ in kinds:
        s.box(*footprint(r["_shape"]), fill, 1, fill)
    s.grid()
    for r, _, edge, wide in kinds:
        s.box(*footprint(r["_shape"]), edge, wide)
    # Pass 2: draw all labels cleanly on top without occlusion
    drawn_labels: list[tuple[float, float, float]] = []
    for r in sized:
        sx, sy, _ = r["size"]
        px, py = s.p(geo.scale(geo.add(*r["_box"]), 0.5))
        label = f"{r['model'][:22]} ({sx:.0f}x{sy:.0f})"
        w = len(label) * 6
        if not any(abs(px - lx) < (w + lw) / 2 + 4 and abs(py - ly) < 12 for lx, ly, lw in drawn_labels):
            c.text(px, py, label, (25, 30, 38), 1, centred=True, paper=(255, 255, 255))
            drawn_labels.append((px, py, w))
    for mlo in server_mlos:
        blo, bhi = mlo["box"]
        mid = ((blo[0] + bhi[0]) / 2, (blo[1] + bhi[1]) / 2)
        px, py = s.p(mid)
        c.text(px, py - 10, f"MLO: {mlo['interior'][:20]}", (140, 20, 100), 1, centred=True, paper=(255, 245, 252))
    # Target crosshair
    tx, ty = s.p((x, y))
    c.line((tx - 14, ty), (tx + 14, ty), (210, 36, 36), 3)
    c.line((tx, ty - 14), (tx, ty + 14), (210, 36, 36), 3)
    c.text(tx, ty + 18, "TARGET", (210, 36, 36), 1, centred=True, paper=(255, 255, 255))
    c.polygon([(0, 0), (size, 0), (size, 40), (0, 40)], (248, 249, 251))
    c.text(14, 14, f"Site plan at ({x:.1f}, {y:.1f}, {z:.1f})  r={radius:.0f} m  north up", (30, 34, 40), 2)
    # North arrow top right
    nx, ny = size - 42, 42
    c.line((nx, ny + 18), (nx, ny - 14), (30, 34, 40), 3)
    c.polygon([(nx, ny - 22), (nx - 7, ny - 8), (nx + 7, ny - 8)], (30, 34, 40))
    c.text(nx, ny - 32, "N", (30, 34, 40), 2, centred=True)
    return pictures.sign(c.save(out_path))


def view_place(x: float, y: float, z: float | None = None, out=None, radius: float | None = None, server=None, size: int | None = None, force: bool = False) -> dict:
    """Render street-level N/S/E/W, overview, top ortho, and a labeled site plan around (x, y, z)."""
    radius, size = 35.0 if radius is None else radius, 960 if size is None else max(200, min(int(size), 3840))
    _spot(x, y, radius, 150)
    out_dir = pictures.folder(out, ("site_plan", *VIEWS), force)
    z, level, roof, _ = _heights(x, y, z, radius)
    origin = (x, y, level)

    rows = objects(x, y, z, radius, "")
    srv = server_objects(server, x, y, z, radius) if server else {"interiors": [], "entities": []}
    site = _site_plan(out_dir / "site_plan.png", x, y, level, radius, rows, srv["interiors"])

    # Pick nearest/largest vanilla drawables (cap at 80 unique models for speed)
    mesh_limit = 80
    seen_models: dict[str, dict] = {}
    placed_local = []
    for r in rows:
        if r["kind"] == "unknown":
            continue
        _, _, pos, turn, *grown = r["_shape"]
        placed_local.append((r["model"], geo.sub(pos, origin), turn, grown))
        if r["model"] not in seen_models:
            seen_models[r["model"]] = r
    chosen = sorted(
        seen_models.values(),
        key=lambda r: (r["away"] > radius * 0.6, -(max(r["size"] or [0]) ** 2), r["away"]),
    )[:mesh_limit]
    model_files, books = {}, set()
    for r in chosen:
        known = vanilla.archetype(r["model"]) or {"name": r["model"], "txd": ""}
        hit = vanilla.file(known["name"], "ydr") or vanilla.file(known["name"], "yft")
        if hit:
            model_files[r["model"]] = hit["at"]
            book = vanilla.file(known["txd"] or "", "ytd")
            if book:
                books.add(book["at"])
    got = fetch([*model_files.values(), *sorted(books)]) if model_files else {}

    wanted: dict = {}
    jobs = []
    for name, at_path in model_files.items():
        if at_path in got:
            wanted[name] = None
            jobs.append((name, got[at_path]))
    # Fall back to boxes for remaining models with known size
    for name, r in seen_models.items():
        if name not in wanted and r.get("size"):
            wanted[name] = [list(r["_shape"][0]), list(r["_shape"][1])]
    # interiors of the server: the edges of their box, which hide nothing
    for i, mlo in enumerate(srv["interiors"]):
        tag = f"srv_mlo_{i}"
        blo, bhi, pos, turn = mlo["_shape"]
        wanted[tag] = {"frame": [list(blo), list(bhi)]}
        placed_local.append((tag, geo.sub(pos, origin), turn, (1.0, 1.0)))

    cam_d = min(max(radius * 0.68, 12.0), 26.0)
    eye_z = 2.4
    cameras = [
        {"name": "street_south", "eye": [0.0, -cam_d, eye_z], "target": [0.0, 0.0, 2.2], "fov": 72},
        {"name": "street_north", "eye": [0.0, cam_d, eye_z], "target": [0.0, 0.0, 2.2], "fov": 72},
        {"name": "street_west", "eye": [-cam_d, 0.0, eye_z], "target": [0.0, 0.0, 2.2], "fov": 72},
        {"name": "street_east", "eye": [cam_d, 0.0, eye_z], "target": [0.0, 0.0, 2.2], "fov": 72},
        {"name": "overview_sw", "eye": [-cam_d * 1.15, -cam_d * 1.25, cam_d * 0.85], "target": [0.0, 0.0, 2.0], "fov": 60},
        {"name": "top_ortho", "eye": [0.0, -0.01, max(radius * 2.2, 60.0)], "target": [0.0, 0.0, 0.0], "ortho": radius * 2.1},
    ]

    from .maps.view import around
    inside = {i for c in cameras for i in around(c["eye"], [(n, p, q, *k) for n, p, q, k in placed_local], wanted)}
    placed_local = [e for i, e in enumerate(placed_local) if i not in inside]

    with tempfile.TemporaryDirectory(prefix="forge-place-view-") as td:
        tmp = Path(td)
        textures = tmp / "textures"
        textures.mkdir()

        def _export(job):
            name, path = job
            rage.to_xml(path, tmp / f"{name}.{'yft' if '.yft' in path.name else 'ydr'}.xml")

        def _export_txd(path):
            rage.to_xml(path, textures / f"{path.stem}.ytd.xml")

        if jobs or books:
            with ThreadPoolExecutor(4) as pool:
                list(pool.map(_export, jobs))
                list(pool.map(_export_txd, [got[b] for b in sorted(books) if b in got]))
                list(pool.map(_export_txd, more_books(tmp, textures)))
        for d in sorted(tmp.rglob("*.dds"), key=lambda d: "game" in d.parts):
            if d.parent != textures:
                dest = textures / d.name
                if not dest.exists():
                    shutil.copyfile(d, dest)
        rendered = blend.run("map_render.py", {
            "folder": str(tmp),
            "textures": str(textures),
            "models": wanted,
            "rooms": [],
            "levels": [],
            "cameras": cameras,
            "frame": None,
            "around": False,
            "outside": False,
            "out": str(out_dir),
            "width": int(size),
            "height": round(int(size) * 0.62),
            "entities": [(n, list(p), list(q), list(k)) for n, p, q, k in placed_local if n in wanted],
        })
    for shot in rendered["pictures"]:
        pictures.sign(shot["file"])
    pics = [site, *(p["file"] for p in rendered.get("pictures", []))]
    return {
        "place": [x, y, round(level, 2)],
        "ground": round(level, 2),
        **({"roof": roof} if roof is not None else {}),
        "site_plan": site,
        "pictures": pics,
        "models_drawn": len(jobs),
        "boxes_drawn": sum(1 for v in wanted.values() if isinstance(v, list)),
        **({"server_interiors": [m["interior"] for m in srv["interiors"]], "server_interiors_drawn": "magenta edges of their box"} if srv["interiors"] else {}),
        **({"blank": rendered["blank"], "warning": "one colour only: the camera stands in something. Another place or --radius"} if rendered.get("blank") else {}),
        **({"missing_textures": rendered["missing_textures"][:8], "grey": "surfaces without their texture"} if rendered.get("missing_textures") else {}),
        "how": "street-level N/S/E/W, overview, top ortho from GTA V archives plus a labeled site plan; lighting in game differs",
    }


def _resolve_weapon_model(name: str) -> str:
    """The model behind WEAPON_PISTOL; any other name as it is."""
    if not name.lower().startswith(("weapon_", "gadget_")):
        return name
    from . import data
    try:
        table = data.table("weapons")
    except ForgeError:
        return name  # no game data here: the name is looked up as it is
    at, model = table.columns.index("name"), table.columns.index("model")
    return next((str(r[model]) for r in table.rows if str(r[at]).lower() == name.lower() and r[model]), name)


def _server_asset(resources, name: str) -> tuple[Path | None, Path | None]:
    """(<name>.ydr or .yft, <name>.ytd) that one of these resources streams."""
    low, model, book = name.lower(), None, None
    for res in resources:
        for f in res.files:
            if not f.lower().startswith("stream/"):
                continue
            last = f.rsplit("/", 1)[-1].lower()
            if last in (f"{low}.ydr", f"{low}.yft"):
                model = model or res.path / f
            elif last == f"{low}.ytd":
                book = book or res.path / f
    return model, book


def _named(raw: str) -> str:
    """A model by its name, its hash (0x6BA514AC) or a weapon's name."""
    if not raw.lower().startswith("0x"):
        return _resolve_weapon_model(raw)
    if not re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}", raw):
        raise ForgeError(f"{raw!r} is no hash", "0x and up to eight digits 0-9 a-f, or a model name")
    known = vanilla.names(int(raw, 16)) if vanilla.ready() else []
    return known[0]["name"] if known else raw


def preview_models(model_names: list[str], out_file, size: int | None = None, server=None, force: bool = False) -> dict:
    """A labelled contact sheet of up to 16 props, vehicles or weapons; a list of peds goes to the sheet of `ped view`."""
    asked = list(dict.fromkeys(m.strip() for m in model_names if m.strip()))
    if not asked:
        raise ForgeError("no models given", "fivemforge vanilla preview prop_cs_cardbox_01 prop_off_chair_01 --out sheet.png")
    from .clothing import ped_catalog
    resources = scope.of(server).resources if server else []
    names = {raw: _named(raw) for raw in asked}
    peds = [raw for raw in asked if ped_catalog.is_known_ped(names[raw], server)]
    if len(peds) == len(asked):
        return ped_catalog.view_peds([names[r] for r in asked], out_file, server=server, size=size, force=force)
    chosen = [raw for raw in asked if raw not in peds][:16]
    out_path = pictures.place(out_file, "prop_sheet.png", force)

    files, books, missing, meta_items, local_items = {}, set(), [], [], []
    need_vehshare = False
    for raw in chosen:
        name = names[raw]
        srv_model, srv_ytd = _server_asset(resources, name)
        if srv_model is not None and mapcheck.escrowed(srv_model):
            missing.append(f"{raw} (encrypted, only its author can open it)")
            continue
        if srv_model is not None:
            local_items.append({"name": raw, "stem": name.lower(), "model": srv_model, "ytd": srv_ytd if srv_ytd and not mapcheck.escrowed(srv_ytd) else None,
                                "ext": srv_model.suffix.lower().lstrip(".")})
            need_vehshare |= srv_model.suffix.lower() == ".yft"
            continue
        hit = (vanilla.file(name, "ydr") or vanilla.file(name, "yft")) if vanilla.ready() else None
        if not hit:
            missing.append(raw)
            continue
        ext = "yft" if hit["at"].lower().endswith(".yft") else "ydr"
        files[name] = hit["at"]
        # its texture dictionary, and <name>.ytd for vehicles and weapons, whose textures share the model name
        for book in ((vanilla.archetype(name) or {}).get("txd"), name):
            known = vanilla.file(book, "ytd") if book else None
            if known:
                books.add(known["at"])
        need_vehshare |= ext == "yft" and ("vehicles.rpf" in hit["at"].lower() or vanilla.has("vehicle", name))
        meta_items.append({"name": raw, "stem": name, "ext": ext})

    if need_vehshare and vanilla.ready():
        vs = vanilla.file("vehshare", "ytd")
        if vs:
            books.add(vs["at"])

    if not meta_items and not local_items:
        if not vanilla.ready():
            raise ForgeError("the game is not indexed yet", "about a minute, reads your GTA V Legacy without changing it", next="fivemforge vanilla index")
        raise ForgeError(f"none of {', '.join(missing)} found in the indexed game", "check names with `fivemforge vanilla find <words>`")

    got = fetch([*files.values(), *sorted(books)]) if (files or books) else {}
    with tempfile.TemporaryDirectory(prefix="forge-propsheet-") as td:
        tmp = Path(td)
        textures = tmp / "textures"
        textures.mkdir()
        render_items = []
        jobs = []
        ytd_jobs = []
        for it in local_items:
            xml_name = f"{it['stem']}.{it['ext']}.xml"
            jobs.append((it["model"], tmp / xml_name))
            if it["ytd"]:
                ytd_jobs.append(it["ytd"])
            render_items.append({"name": it["name"], "file": xml_name})
        for it in meta_items:
            p = got.get(files[it["stem"]])
            if not p:
                missing.append(it["name"])
                continue
            xml_name = f"{it['stem']}.{it['ext']}.xml"
            jobs.append((p, tmp / xml_name))
            render_items.append({"name": it["name"], "file": xml_name})
        for b in sorted(books):
            if b in got:
                ytd_jobs.append(got[b])
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda j: rage.to_xml(j[0], j[1]), jobs))
            list(pool.map(lambda p: rage.to_xml(p, textures / f"{p.stem}.ytd.xml"), ytd_jobs))
            if vanilla.ready():
                list(pool.map(lambda p: rage.to_xml(p, textures / f"{p.stem}.ytd.xml"), more_books(tmp, textures)))
        for d in sorted(tmp.rglob("*.dds"), key=lambda d: "game" in d.parts):
            if d.parent != textures:
                dest = textures / d.name
                if not dest.exists():
                    shutil.copyfile(d, dest)
        res = blend.run("prop_sheet.py", {
            "folder": str(tmp),
            "textures": str(textures),
            "models": render_items,
            "out": str(out_path),
            "size": max(192, min(int(size or 384), 768)),
        })
    return {
        "ok": True,
        "sheet": pictures.sign(out_path),
        "count": res.get("count", len(render_items)),
        "sizes": res.get("sizes", {}),
        **({"missing": missing} if missing else {}),
        **({"not_shown": f"{len(asked) - len(peds) - len(chosen)} more: 16 fit on a sheet"} if len(asked) - len(peds) > len(chosen) else {}),
        **({"peds": peds, "next": f"fivemforge ped view {' '.join(peds[:16])} --out peds.png"} if peds else {}),
        "note": "the red arrow is +Y of the model, where heading 0 points. Which side is the front the picture shows: chairs, machines and doors of the game "
                "mostly look the other way, -Y, so they face you at the heading you look along",
    }

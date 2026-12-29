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
from functools import lru_cache
from pathlib import Path

from . import rage, vanilla
from .maps import bounds, check as mapcheck, geo, meta, models, twins
from .server import scope
from .util import ForgeError, fitting, joaat, load_json, save_json, write_bytes

MAP_ROW, BOUNDS_ROW = 64, 32  # bytes of one entry of fwMapDataStore and BoundsStore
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
    return list(extract("ytd", names).values())


def _touching(kind: str, lo, hi) -> list[str]:
    """Files whose box meets this one. A newer copy of a file takes the place of the plain one."""
    every = _boxes(_home())[kind]
    rows = [n for n, b in every.items() if all(b[i] <= hi[i] and b[i + 3] >= lo[i] for i in range(3))]
    return [n for n in sorted(rows) if twins.copies(kind, n, every.__contains__)[-1] == n]


def holders(model: str, at, radius: float = 0.5) -> dict[str, Path]:
    """{ymap: file} of every map of the game that places this model there, newer copies and older ones."""
    h, lo, hi = meta.name_hash(model), tuple(c - 1 for c in at), tuple(c + 1 for c in at)
    every = _boxes(_home())["ymap"]
    names = {c for n in _touching("ymap", lo, hi) for c in twins.copies("ymap", n, every.__contains__)}
    return {n: p for n, p in extract("ymap", sorted(names)).items()
            if any(meta.name_hash(e["archetypeName"]) == h and math.dist(e["position"], at) <= max(radius, 0.05) for e in meta.load(p)["entities"])}


def extract(kind: str, names: list[str]) -> dict[str, Path]:
    """{name: its file, taken out of the archives} for those the game has."""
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
    return {n: meta.load(p, known) for n, p in extract("ymap", names).items()}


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
    for name, path in extract("ybn", [n for n in _touching("ybn", lo, hi) if "@" not in n and n not in rooms]).items():
        for part in bounds.load(path)["parts"]:
            yield name, part, part.vertices
    seen = set()
    for _, _, e, d, turn, box in _placed(lo, hi):
        spot = tuple(round(c, 1) for c in e["position"])
        if e["_type"] != "CMloInstanceDef" or not d or (d["name"], spot) in seen or any(box[0][i] > hi[i] or box[1][i] < lo[i] for i in (0, 1)):
            continue
        seen.add((d["name"], spot))
        for path in extract("ybn", [d["name"]]).values():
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


# ---- what of a server stands there, and the building at a place ------------------------------------------------------------------------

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
        return twins.split(n)[1].split("@", 1)[-1]

    exact = [n for n in rows if low and low in plain(n)]
    block = "_".join(twins.split(low)[1].split("_")[:2])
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

"""What the installed game has at a place: objects with their map files, the ground, and where there is free room below it.

    at(-52.0, -1294.0, 29.0, radius=20, words="door")   # {"objects", "ground", "free_below", "files"}

The game ships its own index: gta5_cache_y.dat, and one more per pack, hold the box of every placement map and collision file. So only the
few files that touch the place are taken out of the archives. They stay in the cache of this PC; the game folder is only read.
"""

from __future__ import annotations

import shutil
import struct
import tempfile
from functools import lru_cache
from pathlib import Path

from . import rage, vanilla
from .maps import bounds, geo, meta, models
from .util import ForgeError, joaat, load_json, save_json, write_bytes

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
            "size": [round(b - a, 1) for a, b in zip(d["lo"], d["hi"])] if d else None,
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
    if z is None:
        z = ground[0]["z"] if ground else 0.0
    rows = objects(x, y, z, radius, words)
    shown = rows[: max(1, limit)]
    far_models(shown)
    columns = ["model", "away", "at", "heading", "size", "kind", "ymap", "far"]
    level = next((g["z"] for g in ground if g["z"] <= z + 1.0), None)
    return {
        "place": [x, y, round(z, 2)],
        "ground": level,
        "surfaces": ground[:12],
        "free_below": {"square_m": side, "heights": gaps(taken, z if level is None else level + 0.01)[:4]},
        "objects": {"columns": columns, "rows": [[r.get(c) for c in columns] for r in shown], "total": len(rows)},
    }

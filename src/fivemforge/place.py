"""What the installed game has at a place: objects with their map files, the ground, and where there is free room below it.

    at(-52.0, -1294.0, 29.0, radius=20, words="door")   # {"objects", "ground", "free_below", "files"}

The game ships its own index: gta5_cache_y.dat, and one more per pack, hold the box of every placement map and collision file. So only the
few files that touch the place are taken out of the archives. They stay in the cache of this PC; the game folder is only read.
"""

from __future__ import annotations

import shutil
import struct
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from . import blend, rage, vanilla
from .maps import bounds, check as mapcheck, geo, meta, models
from .maps.canvas import Canvas
from .resources import find_resources, is_resource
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


# ---- server overlays, building inspector, world renders and prop sheets ----------------------------------------------------------------


def _server_root(server_path) -> Path:
    p = Path(server_path)
    if not p.exists():
        raise ForgeError(f"no server or resources folder {p}", "check --server path")
    if (p / "resources").is_dir() and not is_resource(p):
        return p / "resources"
    return p


def server_objects(server_path, x: float, y: float, z: float, radius: float) -> dict:
    """Custom map entities and interiors from a server or resources folder that overlap (x +/- radius, y +/- radius)."""
    root = _server_root(server_path)
    found = find_resources(root)
    if not found and root.is_dir():
        found = []
    lo, hi = (x - radius, y - radius, -1e4), (x + radius, y + radius, 1e4)
    interiors, entities, files_by_res = [], [], {}
    for res in found:
        if not (res.path / "stream").is_dir():
            continue
        raw = mapcheck.files(res.path)
        if not (raw.get("ymap") or raw.get("ytyp")):
            continue
        loaded = mapcheck.load(raw, res.path)
        encrypted = (res.path / ".fxap").is_file()
        mlos = {}
        for _, m in loaded.types.values():
            for a in m["archetypes"]:
                if a["_type"] == "CMloArchetypeDef":
                    mlos[meta.name_hash(a["name"])] = a
        res_hit = False
        for _, m in loaded.maps.values():
            for e in m["entities"]:
                pos = e["position"]
                h = meta.name_hash(e["archetypeName"])
                if e["_type"] == "CMloInstanceDef" and h in mlos:
                    mlo = mlos[h]
                    rpts = [pt for r in mlo["rooms"][1:] or mlo["rooms"] for pt in (r["bbMin"], r["bbMax"])]
                    if rpts:
                        blo, bhi = geo.world_box(*geo.bounds(rpts), pos, geo.world(e["rotation"], mlo=True))
                    else:
                        blo, bhi = pos, pos
                    if all(blo[i] <= hi[i] and bhi[i] >= lo[i] for i in (0, 1)):
                        res_hit = True
                        interiors.append({
                            "resource": res.name,
                            "interior": mlo["name"],
                            "at": [round(c, 2) for c in pos],
                            "heading": round(geo.heading(geo.world(e["rotation"], mlo=True)), 1),
                            "rooms": [r["name"] for r in mlo["rooms"][1:]],
                            "box": [[round(c, 1) for c in blo], [round(c, 1) for c in bhi]],
                            "size": [round(bhi[i] - blo[i], 1) for i in range(3)],
                            "encrypted": encrypted,
                        })
                elif all(lo[i] - 5 <= pos[i] <= hi[i] + 5 for i in (0, 1)) and abs(pos[2] - z) <= max(radius * 2, 60):
                    res_hit = True
                    entities.append({
                        "resource": res.name,
                        "model": e["archetypeName"],
                        "at": [round(c, 2) for c in pos],
                        "rotation": e["rotation"],
                        "scale": (e.get("scaleXY", 1.0), e.get("scaleZ", 1.0)),
                    })
        if res_hit:
            files_by_res[res.name] = raw
    return {"interiors": interiors, "entities": entities, "files": files_by_res}


def _ybn_for(lo, hi, model_name: str = "") -> list[str]:
    rows = _touching("ybn", lo, hi)
    if model_name:
        low = model_name.lower()
        exact = [n for n in rows if low in n.lower()]
        if exact:
            return sorted(dict.fromkeys([*exact, *rows[:4]]))[:8]
    return rows[:8]


def _occluders_for(lo, hi) -> list[str]:
    return [n for n in _touching("ymap", lo, hi) if "_occl_" in n.lower() or n.lower().startswith("occl_")][:8]


def building(x: float, y: float, z: float | None = None, radius: float = 35.0, server=None, full: bool = False) -> dict:
    """Inspect buildings at (x, y, z): owning ymap/LOD/collision/occluders, merged-block warnings, and starter MLO envelope."""
    if not (abs(x) < 16000 and abs(y) < 16000 and 0 < radius <= 200):
        raise ForgeError(f"{x:g}, {y:g} with a radius of {radius:g} is no place", "metres; the map ends near 8000, a radius goes up to 200")
    ground, taken = solid(x, y, min(radius, 30.0))
    if z is None:
        z = ground[0]["z"] if ground else 0.0
    level = next((g["z"] for g in ground if g["z"] <= z + 1.0), z)
    rows = objects(x, y, z, radius, "")
    candidates = [r for r in rows if r.get("size") and (max(r["size"][0], r["size"][1]) >= 4.0 or r["size"][2] >= 3.0)]
    candidates.sort(key=lambda r: (r["kind"] != "interior", r["away"], -(r["size"][0] * r["size"][1])))
    shown = candidates if full else candidates[:5]
    far_models(shown)
    free = gaps(taken, level + 0.01)[:4]
    out_buildings = []
    for r in shown:
        sx, sy, sz = r["size"]
        ax, ay, az = r["at"]
        lo = (ax - sx / 2, ay - sy / 2, az - 1.0)
        hi = (ax + sx / 2, ay + sy / 2, az + sz + 1.0)
        area = sx * sy
        merged = max(sx, sy) >= 28.0 or area >= 500.0
        entry = {
            "model": r["model"],
            "kind": r["kind"],
            "away": r["away"],
            "at": r["at"],
            "heading": r["heading"],
            "size": r["size"],
            "ymap": r["ymap"],
            **({"far": r["far"]} if r.get("far") else {}),
            "ybn": _ybn_for(lo, hi, r["model"]),
            "occluders": _occluders_for(lo, hi),
            "merged_block": merged,
            "interior_fit": {
                "at": [round(ax, 2), round(ay, 2), round(level, 2)],
                "heading": r["heading"],
                "max_size": [round(max(sx - 0.8, 1.0), 1), round(max(sy - 0.8, 1.0), 1), round(max(sz - 0.4, 2.2), 1)],
                "ground_z": round(level, 2),
                "free_below": free,
            },
        }
        if merged:
            entry["merged_warning"] = (
                f"{r['model']} spans {sx:.1f} x {sy:.1f} m ({area:.0f} m2): likely a merged block sharing one mesh with neighbors. "
                "Hiding it removes adjacent storefronts. Clone+cut with `asset script`, or build underground using `free_below` + `entrance`."
            )
        out_buildings.append(entry)
    result: dict = {
        "place": [x, y, round(z, 2)],
        "ground": round(level, 2),
        "free_below": free,
        "buildings": out_buildings,
        "total_buildings": len(candidates),
    }
    if len(candidates) > len(shown):
        result["not_shown"] = f"{len(candidates) - len(shown)} more: --full"
    if server:
        srv = server_objects(server, x, y, z, radius)
        if srv["interiors"]:
            result["server_interiors"] = srv["interiors"]
        if srv["entities"]:
            result["server_entities"] = len(srv["entities"])
    return result


def _site_plan(out_path: Path, x: float, y: float, z: float, radius: float, items: list[dict], server_mlos: list[dict]) -> str:
    """Draw a north-up site plan PNG with grid, building footprints, server MLO overlays and target crosshair."""
    from .maps.plan import Sheet

    size = 1100
    c = Canvas(size, size, (248, 249, 251))
    pad = radius * 1.1
    s = Sheet(c, 50, 50, size - 100, size - 100, (x - pad, y - pad), (x + pad, y + pad))
    s.grid()
    c.text(14, 14, f"Site plan at ({x:.1f}, {y:.1f}, {z:.1f})  r={radius:.0f} m  north up", (30, 34, 40), 2)
    # Pass 1: draw footprints largest-first so smaller props stay visible on top
    sized = [r for r in items if r.get("size") and max(r["size"][0], r["size"][1]) >= 2.0]
    sized.sort(key=lambda r: -(r["size"][0] * r["size"][1]))
    for r in sized:
        sx, sy, _ = r["size"]
        q = geo.from_euler(0, 0, r["heading"])
        fill = (210, 224, 242) if r["kind"] == "interior" else (228, 232, 238)
        edge = (46, 94, 168) if r["kind"] == "interior" else (78, 86, 98)
        s.box((-sx / 2, -sy / 2, 0), (sx / 2, sy / 2, 0), r["at"], q, edge, 2, fill)
    for mlo in server_mlos:
        blo, bhi = mlo["box"]
        s.box((blo[0], blo[1], 0), (bhi[0], bhi[1], 0), (0, 0, 0), geo.IDENTITY, (186, 46, 138), 3, (245, 212, 236))
    # Pass 2: draw all labels cleanly on top without occlusion
    drawn_labels: list[tuple[float, float, float]] = []
    for r in sized:
        sx, sy, _ = r["size"]
        px, py = s.p(r["at"])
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
    # North arrow top right
    nx, ny = size - 42, 42
    c.line((nx, ny + 18), (nx, ny - 14), (30, 34, 40), 3)
    c.polygon([(nx, ny - 22), (nx - 7, ny - 8), (nx + 7, ny - 8)], (30, 34, 40))
    c.text(nx, ny - 32, "N", (30, 34, 40), 2, centred=True)
    return c.save(out_path)


def view_place(x: float, y: float, z: float | None = None, out=None, radius: float = 35.0, server=None, size: int = 960) -> dict:
    """Render street-level N/S/E/W, overview, top ortho, and a labeled site plan around (x, y, z)."""
    if not (abs(x) < 16000 and abs(y) < 16000 and 0 < radius <= 150):
        raise ForgeError(f"{x:g}, {y:g} with a radius of {radius:g} is no place", "metres; radius goes up to 150 for rendering")
    out_dir = Path(out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    ground, _ = solid(x, y, min(radius, 30.0))
    if z is None:
        z = ground[0]["z"] if ground else 0.0
    level = next((g["z"] for g in ground if g["z"] <= z + 1.0), z)
    origin = (x, y, level)

    rows = objects(x, y, z, radius, "")
    srv = server_objects(server, x, y, z, radius) if server else {"interiors": [], "entities": [], "files": {}}
    site = _site_plan(out_dir / "site_plan.png", x, y, level, radius, rows, srv["interiors"])

    # Pick nearest/largest vanilla drawables (cap at 80 unique models for speed)
    mesh_limit = 80
    seen_models: dict[str, dict] = {}
    placed_local = []
    for r in rows:
        if r["kind"] == "unknown":
            continue
        local_pos = geo.sub(tuple(r["at"]), origin)
        q = geo.from_euler(0, 0, r["heading"])
        placed_local.append((r["model"], local_pos, q))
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
            sx, sy, sz = r["size"]
            wanted[name] = [[-sx / 2, -sy / 2, -sz / 2], [sx / 2, sy / 2, sz / 2]]
    # Add non-encrypted custom server MLO bounding boxes
    for i, mlo in enumerate(srv["interiors"]):
        tag = f"srv_mlo_{i}"
        blo, bhi = mlo["box"]
        wanted[tag] = [list(geo.sub(tuple(blo), origin)), list(geo.sub(tuple(bhi), origin))]
        placed_local.append((tag, (0.0, 0.0, 0.0), geo.IDENTITY))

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
            "entities": [(n, list(p), list(q)) for n, p, q in placed_local if n in wanted],
        })
    pics = [site, *(p["file"] for p in rendered.get("pictures", []))]
    return {
        "place": [x, y, round(level, 2)],
        "ground": round(level, 2),
        "site_plan": site,
        "pictures": pics,
        "models_drawn": len(jobs),
        "boxes_drawn": sum(1 for v in wanted.values() if isinstance(v, list)),
        **({"server_interiors": [m["interior"] for m in srv["interiors"]]} if srv["interiors"] else {}),
        "how": "street-level N/S/E/W, overview, top ortho from GTA V archives plus a labeled site plan; lighting in game differs",
    }


def _resolve_weapon_model(name: str) -> str:
    low = name.lower()
    if not low.startswith(("weapon_", "gadget_")):
        return name
    try:
        from . import data
        tbl = data.table("weapons")
        cols = list(tbl.columns)
        idx_name = cols.index("name")
        idx_model = cols.index("model")
        for r in tbl.rows:
            if str(r[idx_name]).lower() == low and r[idx_model]:
                return str(r[idx_model])
    except Exception:
        pass
    return name


def _server_asset(server_path, name: str) -> tuple[Path | None, Path | None]:
    """Find a custom <name>.ydr/.yft and optional <name>.ytd inside a server's resources."""
    if not server_path:
        return None, None
    try:
        root = _server_root(server_path)
    except ForgeError:
        return None, None
    low = name.lower()
    model_p: Path | None = None
    ytd_p: Path | None = None
    for res in find_resources(root):
        if not (res.path / "stream").is_dir():
            continue
        for rel in res.files:
            fn = rel.replace("\\", "/").rsplit("/", 1)[-1].lower()
            if fn in (f"{low}.ydr", f"{low}.yft") and model_p is None:
                model_p = res.path / rel
            elif fn == f"{low}.ytd" and ytd_p is None:
                ytd_p = res.path / rel
            if model_p and ytd_p:
                return model_p, ytd_p
    return model_p, ytd_p


def preview_models(model_names: list[str], out_file, size: int = 384, server=None) -> dict:
    """Render a labeled contact sheet PNG of up to 16 props, vehicles, weapons or peds."""
    chosen = list(dict.fromkeys(m.strip() for m in model_names if m.strip()))[:16]
    if not chosen:
        raise ForgeError("no models given", "fivemforge vanilla preview prop_desk_01a prop_off_chair_01 --out sheet.png")

    # Route pure ped preview lists to the single-outfit ped contact sheet renderer.
    from .clothing import ped_catalog
    if all(ped_catalog.is_known_ped(m, server) for m in chosen):
        return ped_catalog.view_peds(chosen, out_file, server=server, size=size)

    files, books, missing, meta_items, local_items = {}, set(), [], [], []
    need_vehshare = False
    for raw in chosen:
        name = raw
        if raw.lower().startswith("0x") and vanilla.ready():
            known_names = vanilla.names(int(raw, 16))
            name = known_names[0]["name"] if known_names else raw
        name = _resolve_weapon_model(name)

        srv_model, srv_ytd = _server_asset(server, name)
        if srv_model is not None:
            local_items.append({"name": raw, "stem": name.lower(), "model": srv_model, "ytd": srv_ytd,
                                "ext": srv_model.suffix.lower().lstrip(".")})
            if srv_model.suffix.lower() == ".yft" and vanilla.ready():
                need_vehshare = True
            continue

        if not vanilla.ready():
            missing.append(raw)
            continue
        hit = vanilla.file(name, "ydr") or vanilla.file(name, "yft")
        if not hit:
            missing.append(raw)
            continue
        ext = "yft" if hit["at"].lower().endswith(".yft") else "ydr"
        files[name] = hit["at"]
        arch = vanilla.archetype(name) or {}
        if arch.get("txd"):
            txd = vanilla.file(arch["txd"], "ytd")
            if txd:
                books.add(txd["at"])
        # Always pull <name>.ytd for vehicles and weapons whose textures share the model name.
        own_ytd = vanilla.file(name, "ytd")
        if own_ytd:
            books.add(own_ytd["at"])
        if ext == "yft" and ("vehicles.rpf" in hit["at"].lower() or vanilla.has("vehicle", name)):
            need_vehshare = True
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
    out_path = Path(out_file).resolve()
    if out_path.suffix.lower() != ".png":
        out_path = out_path / "prop_sheet.png"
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
            "size": max(192, min(int(size), 768)),
        })
    return {
        "ok": True,
        "sheet": str(out_path),
        "count": res.get("count", len(render_items)),
        "sizes": res.get("sizes", {}),
        **({"missing": missing} if missing else {}),
        "note": "red arrow on the floor points +Y (heading 0, front of the prop)",
    }

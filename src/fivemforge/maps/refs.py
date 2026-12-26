"""World-to-script coordinate cross-referencing (`map refs`) and searchable place/MLO atlas (`map atlas`)."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from .. import jslite, pictures
from ..server import quote, scope
from ..util import KNOWLEDGE, ForgeError, fitting, read_text
from . import check as mapcheck, geo, meta
from .canvas import Canvas

NUM = r"-?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?"
_FRACTION = r"-?\d+(?:\.\d+(?:[eE][+-]?\d+)?|[eE][+-]?\d+)"
_VEC = re.compile(rf"\b(?:vec|vector)[234](?:\.create)?\s*\(\s*({NUM})\s*,\s*({NUM})(?:\s*,\s*({NUM}))?(?:\s*,\s*{NUM})?\s*,?\s*\)", re.I)
_TABLE = re.compile(r"\{[^{}]*\}")
_FIELD = re.compile(rf"""(?<![\w.])\[?["']?([xyzXYZ])["']?\]?\s*[=:]\s*({NUM})""")
_ROW = re.compile(rf"(?:[{{\[(]|\([^(),{{}}\[\]]*,)\s*({_FRACTION})\s*,\s*({_FRACTION})\s*,\s*({NUM})(?![\w.])")  # {x, y, z, h}, [x, y, z], SetEntityCoords(ped, x, y, z)
_NO_PLACE = re.compile(r"(?:size|rot\w*|scale|offs\w*|dim\w*|colou?r|rgb\w*|dir\w*|bounds?|extent\w*)[\"']?\]?\s*[=:]\s*(?:new\s+)?$", re.I)
_LUA = re.compile(r"""--\[(=*)\[.*?(?:\]\1\]|\Z)|--[^\n]*|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|\[(=*)\[.*?(?:\]\2\]|\Z)""", re.S)
_SCRIPT_EXTS = {".lua", ".js", ".ts", ".json"}
_SKIP_DIRS = {".git", "node_modules", ".forge", "stream", "stream_enhanced", "cache", "backups"}
MOST = 2_000_000  # bytes of one script; larger ones are bundles or data dumps, and are named in the answer


def _is_world_coord(x: float, y: float, z: float | None) -> bool:
    if abs(x) > 10000 or abs(y) > 10000 or x == y == 0:
        return False
    if abs(x) <= 5 and abs(y) <= 5 and (z is None or abs(z) <= 10):  # a scale, an offset, a colour: the ground at the map's zero is near 70 m
        return False
    return z is None or -250.0 <= z <= 2000.0


def _numbers(text: str):
    """(start, x, y, z or None) of everything in a script that is written like a place."""
    taken: list[tuple[int, int]] = []
    for m in _VEC.finditer(text):
        taken.append(m.span())
        yield m.start(), *(float(g) if g else None for g in m.groups())
    for m in _TABLE.finditer(text):
        got = {k.lower(): float(v) for k, v in _FIELD.findall(m[0])}
        if "x" in got and "y" in got:
            taken.append(m.span())
            yield m.start(), got["x"], got["y"], got.get("z")
    taken.sort()
    i = 0
    for m in _ROW.finditer(text):
        while i < len(taken) and taken[i][1] <= m.start(1):
            i += 1
        x, y, z = map(float, m.groups())
        angles = x % 5 == y % 5 == z % 5 == 0 and max(abs(x), abs(y)) <= 360 or min(abs(x), abs(y)) < 1 or max(abs(x), abs(y)) < 20
        if not angles and (i == len(taken) or m.start(1) < taken[i][0]):
            yield m.start(1), x, y, z


def _extract_file(path: Path, resource: str, base: Path) -> list[dict]:
    text = whole = (read_text(path) or "").replace("\r\n", "\n")
    if path.suffix.lower() == ".lua":
        text = _LUA.sub(lambda m: re.sub(r"[^\n]", " ", m[0]) if m[0].startswith("--") else m[0], text)
    elif path.suffix.lower() != ".json":
        text = jslite.strip_comments(text)
    lines, starts = whole.split("\n"), [0, *(m.end() for m in re.finditer(r"\n", text))]
    hits, line = [], 0
    for at, x, y, z in sorted(_numbers(text), key=lambda r: r[0]):
        if not _is_world_coord(x, y, z) or _NO_PLACE.search(text[max(0, at - 40) : at]):
            continue
        while line + 1 < len(starts) and starts[line + 1] <= at:
            line += 1
        hits.append({
            "resource": resource,
            "file": path.relative_to(base).as_posix(),
            "line": line + 1,
            "pos": [round(x, 2), round(y, 2), round(z, 2) if z is not None else None],
            "snippet": lines[line].strip()[:100] if line < len(lines) else "",
        })
    return hits


def _load_interiors(resources) -> list[dict]:
    """All interiors that a .ytyp of these resources describes and a .ymap places."""
    mlos_by_hash: dict[int, tuple[str, bool, dict]] = {}
    instances: list[tuple[str, dict]] = []
    for res in resources:
        if not (res.path / "stream").is_dir():
            continue
        raw = mapcheck.files(res.path)
        if not (raw.get("ytyp") or raw.get("ymap")):
            continue
        loaded = mapcheck.load(raw, res.path)
        locked = (res.path / ".fxap").is_file()
        for _, m in loaded.types.values():
            for a in m["archetypes"]:
                if a["_type"] == "CMloArchetypeDef":
                    mlos_by_hash[meta.name_hash(a["name"])] = (res.name, locked, a)
        for _, m in loaded.maps.values():
            for e in m["entities"]:
                if e["_type"] == "CMloInstanceDef":
                    instances.append((res.name, e))
    out = []
    for res_name, e in instances:
        entry = mlos_by_hash.get(meta.name_hash(e["archetypeName"]))
        if not entry:
            continue
        owner, locked, mlo = entry
        q = geo.world(e["rotation"], mlo=True)
        q_inv = geo.conj(q)
        pos = e["position"]
        rooms = []
        pts = []
        for i, r in enumerate(mlo["rooms"]):
            if i == 0:
                continue
            pts += [r["bbMin"], r["bbMax"]]
            rooms.append((i, r["name"], r["bbMin"], r["bbMax"]))
        if pts:
            blo, bhi = geo.world_box(*geo.bounds(pts), pos, q)
        else:
            blo, bhi = pos, pos
        out.append({
            "resource": owner,
            "placed_by": res_name,
            "interior": mlo["name"],
            "pos": [round(c, 2) for c in pos],
            "heading": round(geo.heading(q), 1),
            "q_inv": q_inv,
            "origin": pos,
            "rooms": rooms,
            "box": [blo, bhi],
            "encrypted": locked,
        })
    return out


def _match_interior(hit: dict, interiors: list[dict], margin: float = 2.0) -> dict | None:
    """The smallest room around the place; rooms overlap at doors and in stairwells. Only when none is, the nearest within the margin."""
    px, py, pz = hit["pos"]
    axes = (0, 1) if pz is None else (0, 1, 2)
    rows = []
    for mlo in interiors:
        world = (px, py, pz if pz is not None else mlo["origin"][2])
        blo, bhi = mlo["box"]
        if not all(blo[k] - margin <= world[k] <= bhi[k] + margin for k in axes):
            continue
        local = geo.rotate(mlo["q_inv"], geo.sub(world, mlo["origin"]))
        for _, name, lo, hi in mlo["rooms"]:
            gap = max(0.0, *(max(lo[k] - local[k], local[k] - hi[k]) for k in axes))
            if gap <= margin:
                rows.append((round(gap, 2), round(math.prod(hi[k] - lo[k] for k in range(3)), 1), len(rows), mlo, name, local))
    if not rows:
        return None
    gap, size, _, mlo, name, local = min(rows, key=lambda r: r[:3])
    same = [f"{m['interior']}/{n}" for g, v, _, m, n, _ in rows if (g, v) == (gap, size) and (m["interior"], n) != (mlo["interior"], name)]
    return {
        "interior": mlo["interior"],
        "room": name,
        "local": [round(c, 2) if k in axes else None for k, c in enumerate(local)],
        "owner": mlo["resource"],
        **({"beside_the_room_m": gap} if gap else {}),
        **({"or": same[:4]} if same else {}),
    }


def _scripts(resources, unread: list | None = None):
    for res in resources:
        for f in res.files:
            p = res.path / f
            if set(p.relative_to(res.path).parts) & _SKIP_DIRS or p.suffix.lower() not in _SCRIPT_EXTS:
                continue
            try:
                with p.open("rb") as h:
                    locked, large = h.read(4) == b"FXAP", p.stat().st_size > MOST
            except OSError:
                continue
            if not locked and not large:
                yield res.name, res.path, p
            elif unread is not None:
                unread.append(f"{res.name}/{f}: " + ("encrypted (FXAP)" if locked else f"{p.stat().st_size / 1e6:.1f} MB, no script written by hand"))


def _spot(near) -> None:
    if near is not None and len(near) not in (2, 3):
        raise ForgeError(f"--near with {len(near)} number{'s' * (len(near) != 1)}", "--near <x> <y> [z], in metres")


def scan_refs(path, *, near=None, radius: float | None = None, interior: str | None = None,
              resource: str | None = None, limit: int | None = None, full: bool = False) -> dict:
    """Scan scripts for coordinates and cross-reference them with server MLO interiors and rooms."""
    _spot(near)
    radius = 40.0 if radius is None else radius
    s = scope.of(path)
    interiors, names = _load_interiors(s.resources), None
    if interior:
        low = interior.lower()
        chosen = [m for m in interiors if m["interior"].lower() == low] or [m for m in interiors if low in m["interior"].lower()]
        if not chosen:
            raise ForgeError(f"no interior {interior!r} is placed by a map in {path}", "`map atlas` lists the interiors of a server",
                             next=f"fivemforge map atlas {quote(path)}")
        names = {m["interior"] for m in chosen}
    asked = [r for r in s.resources if not resource or r.name.lower() == resource.lower()]
    if not asked:
        raise ForgeError(f"no resource {resource!r} in {path}" if resource else f"no resource in {path}", "the name of its folder")
    results, unread = [], []
    for res_name, res_path, file_path in _scripts(asked, unread):
        for hit in _extract_file(file_path, res_name, res_path):
            x, y, z = hit["pos"]
            if near is not None and (math.hypot(x - near[0], y - near[1]) > radius or len(near) > 2 and z is not None and abs(z - near[2]) > radius):
                continue
            matched = _match_interior(hit, interiors)
            if names is None or matched and matched["interior"] in names:
                results.append(hit | (matched or {}))
    n = len(results) if full else fitting(results, limit, 40, 6000)
    out: dict = {"ok": True, "total": len(results), "refs": results[:n]}
    if len(results) > n:
        out["not_shown"] = f"{len(results) - n} more: --full, --limit, or fewer places with --near, --interior, --resource"
    if unread:
        out["unread"] = unread[:5] + ([f"{len(unread) - 5} more"] if len(unread) > 5 else [])
    return out


def refs_for_interior(path, a: dict, inst: dict | None) -> list[dict]:
    """Local-space script references falling inside one interior, for annotating `map info --picture --refs`."""
    if not inst:
        return []
    q = geo.world(inst["rotation"], mlo=True)
    q_inv = geo.conj(q)
    origin = inst["position"]
    pts = [p for i, r in enumerate(a["rooms"]) if i for p in (r["bbMin"], r["bbMax"])]
    if not pts:
        return []
    blo, bhi = geo.world_box(*geo.bounds(pts), origin, q)
    out = []
    for res_name, res_path, file_path in _scripts(scope.of(path).resources):
        for hit in _extract_file(file_path, res_name, res_path):
            px, py, pz = hit["pos"]
            if not (blo[0] - 2 <= px <= bhi[0] + 2 and blo[1] - 2 <= py <= bhi[1] + 2):
                continue
            if pz is not None and not (blo[2] - 2 <= pz <= bhi[2] + 2):
                continue
            local = geo.rotate(q_inv, geo.sub((px, py, pz if pz is not None else origin[2]), origin))
            out.append({**hit, "local": [round(c, 2) for c in local]})
    return out


def _vanilla_places() -> list[dict]:
    out = []
    path = KNOWLEDGE / "data" / "interiors.json"
    if path.is_file():
        data = json.loads(read_text(path))
        for row in data.get("rows", []):
            name, x, y, z = row[0], row[1], row[2], row[3]
            if x is None or y is None:
                continue
            out.append({"kind": "vanilla_interior", "name": name, "pos": [round(x, 1), round(y, 1), round(z or 0.0, 1)], "dlc": row[8] if len(row) > 8 else ""})
    return out


def _zone_names() -> dict[str, str]:
    path = KNOWLEDGE / "data" / "zones.json"
    if not path.is_file():
        return {}
    data = json.loads(read_text(path))
    return {row[0]: row[1] for row in data.get("rows", []) if len(row) >= 2}


def _atlas_picture(entries: list[dict], out_file) -> str:
    from .plan import Sheet

    pts = [e["pos"] for e in entries if e.get("pos")]
    if not pts:
        return ""
    lo, hi = geo.bounds([(p[0], p[1], 0.0) for p in pts])
    pad = max(hi[0] - lo[0], hi[1] - lo[1], 200.0) * 0.12
    c = Canvas(1200, 1000, (246, 248, 250))
    s = Sheet(c, 60, 40, 1080, 900, (lo[0] - pad, lo[1] - pad), (hi[0] + pad, hi[1] + pad))
    s.grid()
    c.text(16, 12, f"World atlas: {len(entries)} places  north up", (30, 34, 40), 2)
    placed_labels: list[tuple[float, float, float]] = []
    for e in entries:
        px, py = s.p(e["pos"])
        colour = (186, 46, 138) if e["kind"] == "server_mlo" else (38, 104, 188)
        c.polygon([(px, py - 5), (px + 5, py), (px, py + 5), (px - 5, py)], colour)
        label = e["name"][:22]
        tw = len(label) * 6
        if not any(abs(px - lx) < (tw + w) / 2 + 4 and abs(py - ly) < 11 for lx, ly, w in placed_labels):
            c.text(px, py - 12, label, (25, 30, 38), 1, centred=True, paper=(255, 255, 255))
            placed_labels.append((px, py, tw))
    return pictures.sign(c.save(out_file))


def atlas(path, query: str = "", *, near=None, radius: float | None = None, picture=None, limit: int | None = None, full: bool = False,
          force: bool = False) -> dict:
    """Searchable atlas of the interiors of a server and of the game."""
    _spot(near)
    radius = 200.0 if radius is None else radius
    target = pictures.place(picture, "atlas.png", force) if picture else None
    server_mlos = _load_interiors(scope.of(path).resources)
    entries = []
    for m in server_mlos:
        entries.append({
            "kind": "server_mlo",
            "name": m["interior"],
            "resource": m["resource"],
            "pos": m["pos"],
            "heading": m["heading"],
            "rooms": len(m["rooms"]),
            "room_names": [r[1] for r in m["rooms"][:8]],
            "encrypted": m["encrypted"],
        })
    entries += _vanilla_places()
    q_words = query.lower().split()
    if q_words:
        entries = [
            e for e in entries
            if all(w in f"{e['name']} {e.get('resource', '')} {' '.join(e.get('room_names', []))} {e.get('dlc', '')}".lower() for w in q_words)
        ]
    if near is not None:
        entries = [e for e in entries if math.hypot(e["pos"][0] - near[0], e["pos"][1] - near[1]) <= radius]
        entries.sort(key=lambda e: math.hypot(e["pos"][0] - near[0], e["pos"][1] - near[1]))
    else:
        entries.sort(key=lambda e: (e["kind"] != "server_mlo", e["name"].lower()))

    n = len(entries) if full else fitting(entries, limit, 40, 6000)
    out: dict = {"ok": True, "total": len(entries), "places": entries[:n]}
    zones = _zone_names()
    if q_words and zones:
        matched_zones = [f"{code}: {name}" for code, name in zones.items() if all(w in f"{code} {name}".lower() for w in q_words)]
        if matched_zones:
            out["zones"] = matched_zones[:10]
    if len(entries) > n:
        out["not_shown"] = f"{len(entries) - n} more: --full or --limit"
    if target:
        saved = _atlas_picture(entries[:200], target)
        out["picture"] = saved or "nothing to draw: no place found"
        if saved and len(entries) > 200:
            out["picture_shows"] = f"the first 200 of {len(entries)}"
    return out

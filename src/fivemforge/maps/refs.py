"""World-to-script coordinate cross-referencing (`map refs`) and searchable place/MLO atlas (`map atlas`)."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from ..resources import find_resources, is_resource
from ..util import KNOWLEDGE, ForgeError, read_text
from . import check as mapcheck, geo, meta
from .canvas import Canvas

NUM = r"-?\d+(?:\.\d+)?"
_VEC_RX = re.compile(rf"\b(?:vector|vec)[234]\s*\(\s*({NUM})\s*,\s*({NUM})(?:\s*,\s*({NUM}))?(?:\s*,\s*({NUM}))?\s*\)")
_LUA_TBL_RX = re.compile(rf"\{{\s*x\s*=\s*({NUM})\s*,\s*y\s*=\s*({NUM})(?:\s*,\s*z\s*=\s*({NUM}))?(?:[^{{}}]*?)\}}")
_JSON_XYZ_RX = re.compile(rf'"x"\s*:\s*({NUM})\s*,\s*"y"\s*:\s*({NUM})(?:\s*,\s*"z"\s*=\s*({NUM})|\s*,\s*"z"\s*:\s*({NUM}))?')
_SCRIPT_EXTS = {".lua", ".js", ".ts", ".json"}
_SKIP_DIRS = {".git", "node_modules", ".forge", "stream", "stream_enhanced"}


def _root_dir(path) -> Path:
    p = Path(path)
    if not p.exists():
        raise ForgeError(f"no folder {p}", "give a server folder, resources folder or resource")
    if (p / "resources").is_dir() and not is_resource(p):
        return p / "resources"
    return p


def _strip_lua_comment(line: str) -> str:
    idx = line.find("--")
    if idx < 0:
        return line
    if line[idx:idx + 4] == "--[[":
        return line[:idx]
    before = line[:idx]
    if before.count("'") % 2 == 0 and before.count('"') % 2 == 0:
        return before
    return line


def _is_world_coord(x: float, y: float, z: float | None) -> bool:
    if abs(x) > 10000 or abs(y) > 10000:
        return False
    if x == 0.0 and y == 0.0 and (z is None or z == 0.0):
        return False
    # Filter obvious scale/color/UI vectors
    if abs(x) < 1.0 and abs(y) < 1.0 and (z is None or abs(z) < 5.0):
        return False
    if z is not None and (z < -250.0 or z > 2000.0):
        return False
    return True


def _extract_file(path: Path, resource: str, base: Path) -> list[dict]:
    ext = path.suffix.lower()
    text = read_text(path)
    if not text or len(text) > 2_000_000:
        return []
    rel = path.relative_to(base).as_posix()
    hits = []
    in_block = False
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw
        if ext == ".lua":
            if in_block:
                end = line.find("]]")
                if end < 0:
                    continue
                line = line[end + 2:]
                in_block = False
            if "--[[" in line:
                start = line.find("--[[")
                end = line.find("]]", start + 4)
                if end < 0:
                    line = line[:start]
                    in_block = True
                else:
                    line = line[:start] + line[end + 2:]
            line = _strip_lua_comment(line)
        elif ext in (".js", ".ts"):
            s = line.lstrip()
            if s.startswith("//"):
                continue
        found_spans = set()
        for rx in (_VEC_RX, _LUA_TBL_RX, _JSON_XYZ_RX):
            for m in rx.finditer(line):
                span = m.span()
                if any(a <= span[0] and span[1] <= b for a, b in found_spans):
                    continue
                found_spans.add(span)
                try:
                    x, y = float(m.group(1)), float(m.group(2))
                    z_raw = m.group(3) if len(m.groups()) >= 3 else None
                    if z_raw is None and rx is _JSON_XYZ_RX and len(m.groups()) >= 4:
                        z_raw = m.group(4)
                    z = float(z_raw) if z_raw is not None else None
                except (TypeError, ValueError):
                    continue
                if not _is_world_coord(x, y, z):
                    continue
                hits.append({
                    "resource": resource,
                    "file": rel,
                    "line": lineno,
                    "pos": [round(x, 2), round(y, 2), round(z, 2) if z is not None else None],
                    "snippet": raw.strip()[:120],
                })
    return hits


def _load_interiors(root: Path) -> list[dict]:
    """Load all custom interiors placed by .ymap + .ytyp under root."""
    mlos_by_hash: dict[int, tuple[str, bool, dict]] = {}
    instances: list[tuple[str, dict]] = []
    for res in find_resources(root):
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
    px, py, pz = hit["pos"]
    z = pz if pz is not None else None
    for mlo in interiors:
        blo, bhi = mlo["box"]
        if not (blo[0] - margin <= px <= bhi[0] + margin and blo[1] - margin <= py <= bhi[1] + margin):
            continue
        if z is not None and not (blo[2] - margin <= z <= bhi[2] + margin):
            continue
        world_pt = (px, py, z if z is not None else mlo["origin"][2])
        local = geo.rotate(mlo["q_inv"], geo.sub(world_pt, mlo["origin"]))
        room_name = ""
        for _, rname, rlo, rhi in mlo["rooms"]:
            if all(rlo[k] - margin <= local[k] <= rhi[k] + margin for k in range(3) if (k < 2 or z is not None)):
                room_name = rname
                break
        return {"interior": mlo["interior"], "room": room_name, "local": [round(c, 2) for c in local], "owner": mlo["resource"]}
    return None


def _iter_scripts(root: Path, only_resource: str | None = None):
    for res in find_resources(root):
        if only_resource and res.name.lower() != only_resource.lower():
            continue
        for f in res.files:
            p = res.path / f
            parts = set(p.relative_to(res.path).parts)
            if parts & _SKIP_DIRS or p.suffix.lower() not in _SCRIPT_EXTS:
                continue
            if p.suffix.lower() == ".lua":
                try:
                    if p.read_bytes()[:4] == b"FXAP":
                        continue
                except OSError:
                    continue
            yield res.name, res.path, p


def scan_refs(path, *, near=None, radius: float = 40.0, interior: str | None = None,
              resource: str | None = None, limit: int = 40, full: bool = False) -> dict:
    """Scan scripts for coordinates and cross-reference them with server MLO interiors and rooms."""
    root = _root_dir(path)
    interiors = _load_interiors(root)
    if interior:
        low = interior.lower()
        chosen = [m for m in interiors if m["interior"].lower() == low] or [m for m in interiors if low in m["interior"].lower()]
        if not chosen:
            raise ForgeError(f"no interior {interior!r} found under {root}", "run `map atlas` to list interiors")
        interiors_filter = {m["interior"] for m in chosen}
    else:
        interiors_filter = None

    results = []
    for res_name, res_path, file_path in _iter_scripts(root, resource):
        for hit in _extract_file(file_path, res_name, res_path):
            if near is not None:
                dx, dy = hit["pos"][0] - near[0], hit["pos"][1] - near[1]
                if math.hypot(dx, dy) > radius:
                    continue
                if len(near) >= 3 and hit["pos"][2] is not None and abs(hit["pos"][2] - near[2]) > radius:
                    continue
            matched = _match_interior(hit, interiors)
            if interiors_filter is not None and (not matched or matched["interior"] not in interiors_filter):
                continue
            if matched:
                hit.update(matched)
            results.append(hit)

    shown = results if full else results[:max(1, limit)]
    out: dict = {"ok": True, "total": len(results), "refs": shown}
    if len(results) > len(shown):
        out["not_shown"] = f"{len(results) - len(shown)} more: --full or --limit"
    return out


def refs_for_interior(path, a: dict, inst: dict | None) -> list[dict]:
    """Local-space script references falling inside one interior, for annotating `map info --picture --refs`."""
    if not inst:
        return []
    root = _root_dir(path)
    q = geo.world(inst["rotation"], mlo=True)
    q_inv = geo.conj(q)
    origin = inst["position"]
    pts = [p for i, r in enumerate(a["rooms"]) if i for p in (r["bbMin"], r["bbMax"])]
    if not pts:
        return []
    blo, bhi = geo.world_box(*geo.bounds(pts), origin, q)
    out = []
    for res_name, res_path, file_path in _iter_scripts(root):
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
    return c.save(out_file)


def atlas(path, query: str = "", *, near=None, radius: float = 200.0, picture=None, limit: int = 30, full: bool = False) -> dict:
    """Unified searchable atlas of server MLOs, vanilla interiors and script reference counts."""
    root = _root_dir(path)
    server_mlos = _load_interiors(root)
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

    shown = entries if full else entries[:max(1, limit)]
    out: dict = {"ok": True, "total": len(entries), "places": shown}
    zones = _zone_names()
    if q_words and zones:
        matched_zones = [f"{code}: {name}" for code, name in zones.items() if all(w in f"{code} {name}".lower() for w in q_words)]
        if matched_zones:
            out["zones"] = matched_zones[:10]
    if len(entries) > len(shown):
        out["not_shown"] = f"{len(entries) - len(shown)} more: --full or --limit"
    if picture:
        if Path(picture).suffix.lower() != ".png":
            raise ForgeError(f"{picture} is not a .png", "atlas picture is saved as PNG")
        saved = _atlas_picture(entries[:200], picture)
        if saved:
            out["picture"] = saved
    return out

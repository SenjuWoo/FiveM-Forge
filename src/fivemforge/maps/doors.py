"""Extract all door entities of an MLO interior, with world transforms, room/portal labels,
entity-set separation and double-door pairing computed from bounding-box free edges.
"""
from __future__ import annotations

import math
import re

from . import geo, meta, models, plan
from .check import Loaded
from ..util import fitting

DOOR_SPECIAL_ATTRS = frozenset({5, 6, 7, 8, 9, 10})
SHUTTER_ATTRS = frozenset({6, 10})
SLIDING_ATTRS = frozenset({7, 9})
DOOR_NAME_RE = re.compile(r"(?:^|_)doors?(?:_|\d|$)|shutter|roll_?up|garage_?door", re.I)
DOUBLE_EDGE_TOL = 0.2
DOUBLE_Z_TOL = 0.25
OPPOSITE_DEG_TOL = 15.0


def _r(p, n: int = 3) -> list[float]:
    return [round(float(c), n) + 0.0 for c in p]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "door"


def _room_name(rooms: list[dict], idx: int) -> str:
    if idx == 0 or not (0 <= idx < len(rooms)):
        return "outside"
    name = rooms[idx].get("name") or f"room_{idx}"
    return "outside" if name.lower() == "limbo" else name


def _door_kind(special: int, name: str) -> str:
    if special in SHUTTER_ATTRS or re.search(r"shutter|roll_?up|garage_?door", name, re.I):
        return "shutter"
    if special == 8 or re.search(r"bollard|barrier|gate", name, re.I):
        return "moving"
    if special in SLIDING_ATTRS or re.search(r"sliding", name, re.I):
        return "sliding"
    return "swing"


def _is_door(name: str, arch: dict | None, model_info: dict | None) -> bool:
    if arch:
        if int(arch.get("specialAttribute") or 0) in DOOR_SPECIAL_ATTRS:
            return True
        if int(arch.get("flags") or 0) & (1 << 26):
            return True
    if model_info and model_info.get("kind") == "door":
        return True
    return bool(DOOR_NAME_RE.search(name))


def _free_edge_world(bb_min, bb_max, pos_world, q_world) -> tuple[float, float, float]:
    """Compute the midpoint of the free vertical edge (farthest from the local hinge origin)."""
    dx = bb_max[0] - bb_min[0]
    dy = bb_max[1] - bb_min[1]
    mid_z = (bb_min[2] + bb_max[2]) * 0.5
    if dx >= dy:
        ex = bb_min[0] if abs(bb_min[0]) >= abs(bb_max[0]) else bb_max[0]
        local = (ex, (bb_min[1] + bb_max[1]) * 0.5, mid_z)
    else:
        ey = bb_min[1] if abs(bb_min[1]) >= abs(bb_max[1]) else bb_max[1]
        local = ((bb_min[0] + bb_max[0]) * 0.5, ey, mid_z)
    return geo.add(pos_world, geo.rotate(q_world, local))


def _label_for(idx: int | None, pos_local, mlo: dict, location_idx: int | None = None) -> tuple[str, str]:
    """Return (label, place_source) from portal attachments, room attachments, or nearest room box."""
    rooms = mlo["rooms"]
    if idx is not None:
        for pi, p in enumerate(mlo["portals"]):
            if idx in (p.get("attachedObjects") or ()):
                a = _room_name(rooms, int(p.get("roomFrom") or 0))
                b = _room_name(rooms, int(p.get("roomTo") or 0))
                return (a if a == b else f"{a} <-> {b}"), f"portal {pi}"
        for ri, r in enumerate(rooms):
            if ri and idx in (r.get("attachedObjects") or ()):
                return _room_name(rooms, ri), f"room {ri}"
    if location_idx is not None and 0 <= location_idx < len(rooms):
        return _room_name(rooms, location_idx), f"room {location_idx}"
    best_name, best_dist = "outside", float("inf")
    for ri, r in enumerate(rooms):
        if not ri:
            continue
        lo, hi = r["bbMin"], r["bbMax"]
        dx = max(0.0, lo[0] - pos_local[0], pos_local[0] - hi[0])
        dy = max(0.0, lo[1] - pos_local[1], pos_local[1] - hi[1])
        dz = max(0.0, lo[2] - pos_local[2], pos_local[2] - hi[2])
        d = math.sqrt(dx * dx + dy * dy + dz * dz)
        if d < best_dist:
            best_dist = d
            best_name = _room_name(rooms, ri)
    return best_name, "nearest_room"


def _opposite(h1: float, h2: float) -> bool:
    diff = abs((h1 - h2) % 360.0)
    return abs(diff - 180.0) <= OPPOSITE_DEG_TOL


def _pair_group(leaves: list[dict]) -> list[dict]:
    """Greedily pair opposite-heading leaves whose free edges meet within DOUBLE_EDGE_TOL."""
    cands: list[tuple[float, int, int]] = []
    for i in range(len(leaves)):
        a = leaves[i]
        if a["kind"] in ("shutter", "moving") or a.get("_edge") is None:
            continue
        for j in range(i + 1, len(leaves)):
            b = leaves[j]
            if b["kind"] in ("shutter", "moving") or b.get("_edge") is None:
                continue
            if abs(a["coords"][2] - b["coords"][2]) > DOUBLE_Z_TOL:
                continue
            if not _opposite(a["heading"], b["heading"]):
                continue
            dist = math.dist(a["_edge"], b["_edge"])
            if dist <= DOUBLE_EDGE_TOL:
                cands.append((dist, i, j))
    cands.sort(key=lambda r: (r[0], r[1], r[2]))
    used: set[int] = set()
    entries: list[dict] = []
    for dist, i, j in cands:
        if i in used or j in used:
            continue
        used.update((i, j))
        a, b = leaves[i], leaves[j]
        mid = _r(geo.scale(geo.add(a["coords"], b["coords"]), 0.5), 3)
        entries.append({
            "label": a["label"],
            "kind": a["kind"],
            "double": True,
            "coords": mid,
            "gap_m": round(dist, 3),
            "entity_set": a["entity_set"],
            "doors": [
                {"model": a["model"], "hash": a["hash"], "coords": a["coords"], "heading": a["heading"]},
                {"model": b["model"], "hash": b["hash"], "coords": b["coords"], "heading": b["heading"]},
            ],
        })
    for i, a in enumerate(leaves):
        if i not in used:
            entries.append({
                "label": a["label"],
                "kind": a["kind"],
                "double": False,
                "model": a["model"],
                "hash": a["hash"],
                "coords": a["coords"],
                "heading": a["heading"],
                "entity_set": a["entity_set"],
            })
    entries.sort(key=lambda e: (e["entity_set"] or "", e["label"], e["coords"][0], e["coords"][1]))
    return entries


def extract(files: Loaded, *, interior: str | None = None, sets: tuple[str, ...] = (), full: bool = False) -> dict:
    """Extract door entities and paired lock entries for one interior."""
    interiors = [a for _, m in files.types.values() for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"]
    mlo = plan.pick_interior(interiors, interior)
    want_h = meta.name_hash(mlo["name"])
    inst = next((e for _, y in files.maps.values() for e in y["entities"]
                 if e["_type"] == "CMloInstanceDef" and meta.name_hash(e["archetypeName"]) == want_h), None)
    if inst:
        mlo_pos = inst["position"]
        q_mlo = geo.world(inst["rotation"], mlo=True)
        default_sets = {meta.name_hash(s) for s in inst.get("defaultEntitySets") or ()}
        placed = True
    else:
        mlo_pos = (0.0, 0.0, 0.0)
        q_mlo = geo.IDENTITY
        default_sets = set()
        placed = False

    by_hash: dict[int, dict] = {}
    for _, m in files.types.values():
        for a in m["archetypes"]:
            by_hash[meta.name_hash(a["name"])] = a

    wanted_sets = {s.lower() for s in sets if s.lower() != "all"}
    include_all_sets = "all" in {s.lower() for s in sets}

    def collect_entity(ent: dict, idx: int | None, set_name: str | None, loc_idx: int | None) -> dict | None:
        name = ent["archetypeName"]
        h = meta.name_hash(name)
        arch = by_hash.get(h)
        minfo = models.find(h) if not arch else None
        if not _is_door(name, arch, minfo):
            return None
        special = int(arch.get("specialAttribute") or 0) if arch else 0
        q_world = geo.mul(q_mlo, geo.world(ent["rotation"], mlo=False))
        pos_world = geo.add(mlo_pos, geo.rotate(q_mlo, ent["position"]))
        label, _ = _label_for(idx, ent["position"], mlo, loc_idx)
        bb = (arch["bbMin"], arch["bbMax"]) if arch else ((minfo["lo"], minfo["hi"]) if minfo else None)
        edge = _free_edge_world(bb[0], bb[1], pos_world, q_world) if bb else None
        return {
            "model": name,
            "hash": h & 0xFFFFFFFF,
            "kind": _door_kind(special, name),
            "coords": _r(pos_world, 3),
            "heading": round(geo.heading(q_world), 1),
            "label": label,
            "entity_set": set_name,
            "_edge": edge,
        }

    groups: dict[str | None, list[dict]] = {None: []}
    for i, ent in enumerate(mlo.get("entities") or ()):
        leaf = collect_entity(ent, i, None, None)
        if leaf:
            groups[None].append(leaf)

    set_summary: dict[str, dict] = {}
    for s in mlo.get("entitySets") or ():
        sname = s["name"]
        sh = meta.name_hash(sname)
        is_default = sh in default_sets
        if wanted_sets and sname.lower() not in wanted_sets and not include_all_sets:
            set_summary[sname] = {"default": is_default, "included": False, "doors": 0}
            continue
        locs = s.get("locations") or []
        found_s: list[dict] = []
        for i, ent in enumerate(s.get("entities") or ()):
            loc = locs[i] if i < len(locs) else None
            leaf = collect_entity(ent, None, sname, loc)
            if leaf:
                found_s.append(leaf)
        if found_s:
            groups[sname] = found_s
        set_summary[sname] = {"default": is_default, "included": True, "doors": len(found_s)}

    locks: list[dict] = []
    seen_ids: dict[str, int] = {}
    total_entities = 0
    for key in [None, *(k for k in groups if k is not None)]:
        leaves = groups[key]
        total_entities += len(leaves)
        for entry in _pair_group(leaves):
            base_id = _slug(f"{mlo['name']}_{key or 'base'}_{entry['label']}")
            n = seen_ids.get(base_id, 0) + 1
            seen_ids[base_id] = n
            entry["id"] = f"{base_id}_{n}" if n > 1 else base_id
            locks.append(entry)

    double_n = sum(1 for x in locks if x["double"])
    shown = locks if full else locks[: fitting(locks, None, 20, 4500)]
    out: dict = {
        "interior": mlo["name"],
        "placed": placed,
        "door_entities": total_entities,
        "locks_total": len(locks),
        "single": len(locks) - double_n,
        "double": double_n,
        "locks": shown,
    }
    if set_summary:
        out["entity_sets"] = set_summary
    if not placed:
        out["note"] = "no CMloInstanceDef found: coords are local to the interior origin"
    if len(locks) > len(shown):
        out["not_shown"] = f"{len(locks) - len(shown)} more: --full or --out doors.json"
    return out


def _lua_str(s: str) -> str:
    return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'") + "'"


def to_lua(result: dict) -> str:
    """Render an extracted door catalog as a Lua table usable by `recipe doorlock-sync`."""
    lines = [
        "-- Generated by `fivemforge map doors`",
        "DoorCatalog = {",
        f"    interior = {_lua_str(result['interior'])},",
        "    doors = {",
    ]
    for entry in result.get("locks") or []:
        eset = _lua_str(entry["entity_set"]) if entry.get("entity_set") else "nil"
        c = entry["coords"]
        if entry["double"]:
            leaves = ", ".join(
                f"{{ model = {d['hash']}, coords = vector3({d['coords'][0]}, {d['coords'][1]}, {d['coords'][2]}), heading = {d['heading']} }}"
                for d in entry["doors"]
            )
            lines.append(
                f"        {{ id = {_lua_str(entry['id'])}, label = {_lua_str(entry['label'])}, "
                f"kind = {_lua_str(entry['kind'])}, entitySet = {eset}, "
                f"coords = vector3({c[0]}, {c[1]}, {c[2]}), double = true, doors = {{ {leaves} }} }},"
            )
        else:
            lines.append(
                f"        {{ id = {_lua_str(entry['id'])}, label = {_lua_str(entry['label'])}, "
                f"kind = {_lua_str(entry['kind'])}, entitySet = {eset}, "
                f"model = {entry['hash']}, coords = vector3({c[0]}, {c[1]}, {c[2]}), heading = {entry['heading']}, double = false }},"
            )
    lines.extend(["    },", "}", ""])
    return "\n".join(lines)

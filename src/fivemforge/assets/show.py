"""Short answers from the converter's long ones."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from ..util import clip, rel
from . import is_twin, material_names, mib


def texture(t: dict) -> str:
    return f"{t['name']} {t['width']}x{t['height']} {t['format']} {t['mips']} mip{'s' if t['mips'] != 1 else ''} {round(t['bytes'] / 1024)} KiB"


def size(box) -> list[float]:
    return [round(b - a, 2) for a, b in zip(*box)]


def bounds(box) -> dict:
    """Local bounds of a model or collision box: min/max corners, centre and extent in metres."""
    lo, hi = box
    return {
        "min": [round(float(a), 3) for a in lo],
        "max": [round(float(b), 3) for b in hi],
        "centre": [round((float(a) + float(b)) / 2, 3) for a, b in zip(lo, hi)],
        "size_m": [round(float(b) - float(a), 3) for a, b in zip(lo, hi)],
    }


def axes(box) -> dict:
    """Which local axis is the long one and what the GTA frame means for placing or attaching the model."""
    ext = dict(zip("XYZ", bounds(box)["size_m"]))
    order = sorted(ext, key=ext.get, reverse=True)
    return {
        "frame": "GTA V model space: +Y front and length, +X right side and width, +Z up; [0,0,0] is the model origin used by offsets and attachment",
        "extent_m": ext,
        "longest_axis": order[0],
        "middle_axis": order[1],
        "shortest_axis": order[2],
        "top_face": "+Z",
        "wheel_sides": "-X (left) and +X (right)",
        "note": "A vehicle has its front at max Y, its wheels at both ends of X and its top at max Z. A weapon points along +X. Props differ. The measured axes show when a prop was made differently; offset from bounds_m.centre for arithmetic placement.",
    }


def part_box(p: dict) -> dict:
    b = bounds(p["box"])
    return {"type": p.get("type", ""), "centre": b["centre"], "size_m": b["size_m"], "min": b["min"], "max": b["max"]}


def collision(c: dict | None, limit: int = 12) -> dict | None:
    if not c:
        return None
    names = material_names()
    out = {
        "type": c["type"],
        "polygons": c["polygons"],
        "materials": {names.get(k, k): n for k, n in sorted(c["materials"].items(), key=lambda kv: -kv[1])[:12]},
        "size_m": size(c["box"]),
        "bounds_m": bounds(c["box"]),
        "axes": axes(c["box"]),
    }
    if c["parts"] > 1:
        out["parts"] = c["kinds"]
    if c.get("part_boxes"):
        out["part_boxes"] = clip([part_box(p) for p in c["part_boxes"]], limit, "--full shows all")
        if c.get("part_boxes_not_listed"):
            out["part_boxes_not_listed"] = c["part_boxes_not_listed"]
    return out


def model(m: dict, materials: int = 12, limit: int = 12) -> dict:
    lods = {
        k: f"{v['triangles']} triangles, {v['vertices']} vertices, {v['parts']} part{'s' if v['parts'] != 1 else ''}, to {v['distance']:g} m"
        for k, v in m["lods"].items()
    }
    out = {"name": m["name"], "lods": lods, "size_m": size(m["box"]), "bounds_m": bounds(m["box"]), "axes": axes(m["box"])}
    rows = [f"{x['shader']}: " + (", ".join(f"{k}={v}" for k, v in x["textures"].items() if v) or "no textures") for x in m["materials"]]
    out["materials"] = rows if len(rows) <= materials else rows[:materials] + [f"... {len(rows) - materials} more"]
    outside = sorted({t for x in m["materials"] for t in x["external"]})
    if outside:
        out["textures_from_elsewhere"] = outside if len(outside) <= 20 else outside[:20] + [f"... {len(outside) - 20} more"]
    if m["bones"]:
        out["bones"] = m["bones"]
    if m["collision"]:
        out["collision"] = collision(m["collision"], limit)
    if m["lights"]:
        out["lights"] = len(m["lights"])
    broken = {k: v for k, v in m["broken"].items() if v}
    if broken:
        out["broken"] = broken
    return out


def _once(value, seen: set):
    """The answer with every long explanation in it only the first time."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in ("frame", "note") and isinstance(v, str) and len(v) > 60:
                if v in seen:
                    continue
                seen.add(v)
            out[k] = _once(v, seen)
        return out
    return [_once(v, seen) for v in value] if isinstance(value, list) else value


def one(a: dict, limit: int = 12) -> dict:
    """A single file, the parts a person asks about."""
    return _once(_one(a, limit), set())


def _one(a: dict, limit: int) -> dict:
    out = {k: a[k] for k in ("file", "type", "edition", "kind", "stored_as") if a.get(k)}
    if "virtual_bytes" in a:
        out["memory_mib"] = {"virtual": mib(a["virtual_bytes"]), "physical": mib(a["physical_bytes"])}
    out["file_kib"] = round(a["bytes"] / 1024, 1)
    if a.get("textures"):
        rows = sorted(a["textures"], key=lambda t: -t["bytes"])
        out["textures"] = clip([texture(t) for t in rows], limit, "--full shows all")
    models = sorted((m for m in a.get("models") or [] if m["lods"]), key=lambda m: -sum(x["triangles"] for x in m["lods"].values()))
    if models:
        out["models"] = clip([model(m, limit=limit) for m in models[:3]], 3) | {"total": len(models)}
        if a.get("type") == "ydd" and any(x["shader"].startswith("ped") for m in models for x in m["materials"]):
            out["box_note"] = "clothing keeps its box one metre above its vertices: take 1 off z for the place on the ped (hip at 0, soles at -1)"
    f = a.get("fragment")
    if f:
        out["fragment"] = {
            "groups": clip(f["groups"], limit * 2, "--full shows all"),
            "mass_kg": round(sum(c["mass"] for c in f["children"]), 1),
            "collision": collision(f["collision"], limit),
            "cloth": f["cloth"],
            "vehicle_glass": f["vehicle_glass"],
        }
    if a.get("collision"):
        out["collision"] = collision(a["collision"], limit)
    if a.get("archetypes") is not None:
        out["archetypes"] = clip([archetype(x) for x in a["archetypes"]], limit, "--full shows all")
    if "mlo_instances" in a:
        used = Counter(e["archetype"] for e in a["entities"])
        out |= {
            k: a[k] for k in ("parent", "flags", "content_flags", "car_generators", "grass_batches", "occluders", "physics_dictionaries") if a.get(k)
        }
        out["mlo_instances"] = a["mlo_instances"]
        out["entities"] = {"total": len(a["entities"]), "archetypes": dict(used.most_common(limit))}
        out["entities_box"] = a["entities_box"]
    for key in ("clips", "streams", "animations", "xml_problems", "note"):
        if a.get(key):
            out[key] = clip(a[key], limit, "--full shows all") if isinstance(a[key], list) else a[key]
    return out


def archetype(x: dict) -> dict:
    out = {"name": x["name"], "kind": x["kind"], "asset": x["asset_type"], "lod_m": x["lod_distance"], "flags": x["flags"],
           "size_m": size(x["box"]), "bounds_m": bounds(x["box"]), "axes": axes(x["box"])}
    out |= {k: x[k] for k in ("texture_dictionary", "drawable_dictionary", "physics_dictionary", "clip_dictionary") if x[k]}
    if x["rooms"] is not None:
        out["rooms"] = {r["name"]: r["entities"] for r in x["rooms"]}
        out["portals"] = [f"{p['from']}-{p['to']}" + (f" flags {p['flags']}" if p["flags"] else "") for p in x["portals"]]
        out["entities"] = len(x["entities"])
        if x["entity_sets"]:
            out["entity_sets"] = {s["name"]: len(s["entities"]) for s in x["entity_sets"]}
    if x["extensions"]:
        out["extensions"] = x["extensions"]
    return out


def row(path: Path, root: Path, a: dict) -> dict:
    """One line of a folder listing."""
    out = {"file": rel(path, root)}
    if not a.get("ok"):
        return out | {"error": a["error"]}
    if "virtual_bytes" not in a:
        return out | {"kind": a.get("kind") or a["type"]}
    out |= {"virtual_mib": mib(a["virtual_bytes"]), "physical_mib": mib(a["physical_bytes"])}
    if a["edition"] == "enhanced":
        out["edition"] = "enhanced"
    if a.get("textures"):
        big = max(a["textures"], key=lambda t: t["width"] * t["height"])
        out["textures"] = f"{len(a['textures'])}, largest {big['width']}x{big['height']}"
    if a.get("models"):
        out["triangles"] = sum(m["lods"].get("high", {"triangles": 0})["triangles"] for m in a["models"])
    for key in ("archetypes", "entities"):
        if a.get(key):
            out[key] = len(a[key])
    if a["type"] == "ybn" and a.get("collision"):
        out["polygons"] = a["collision"]["polygons"]
    return out


FINE = (None, "AWC audio", "sound metadata", "XML text", "xml text")


def many(paths: list[Path], root: Path, answers: list[dict], limit: int) -> dict:
    twins = [(p, a) for p, a in zip(paths, answers) if is_twin(p)]
    rest = [(p, a) for p, a in zip(paths, answers) if not is_twin(p)]
    extra = {}
    if twins and rest:  # a client loads one of the two folders: counting both would double everything
        extra = {
            "stream_enhanced": {
                "files": len(twins),
                "memory_mib": mib(sum(a["virtual_bytes"] + a["physical_bytes"] for _, a in twins if "virtual_bytes" in a)),
            }
        }
        paths, answers = zip(*rest)
    rows = [row(p, root, a) for p, a in zip(paths, answers)]
    good = [a for a in answers if a.get("ok") and "virtual_bytes" in a]
    rows.sort(key=lambda r: -(r.get("physical_mib", 0) + r.get("virtual_mib", 0)))
    odd = [r for r in rows if "error" in r or r.get("kind") not in FINE]
    out = {
        "files": len(rows),
        "types": dict(Counter(p.suffix.lower() for p in paths).most_common()),
        "editions": dict(Counter(a["edition"] for a in good if a["edition"] != "both")),
        "memory_mib": {"virtual": mib(sum(a["virtual_bytes"] for a in good)), "physical": mib(sum(a["physical_bytes"] for a in good))},
        "largest": clip([r for r in rows if r not in odd], limit, "--limit 200 lists more; `fivemforge asset info <file>` opens one"),
    } | extra
    if odd:
        out["not_readable"] = clip(odd, limit)
    return out

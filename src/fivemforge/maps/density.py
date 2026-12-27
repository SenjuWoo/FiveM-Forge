"""Offline `.ymap` `streamingExtents` overlap analyzer for `MapDataLoadedNode` hotspots."""
from __future__ import annotations

import math
from collections import Counter

from ..util import ForgeError, clip

DEFAULT_POOL = 1950
OVERSIZED_SPAN = 1000.0
CLUSTER_DIST = 150.0


def _collect(loaded_by_resource: dict) -> list[dict]:
    items: list[dict] = []
    for res_name, loaded in loaded_by_resource.items():
        for path, m in getattr(loaded, "maps", {}).values():
            lo = m.get("streamingExtentsMin")
            hi = m.get("streamingExtentsMax")
            if not (isinstance(lo, (tuple, list)) and isinstance(hi, (tuple, list)) and len(lo) >= 3 and len(hi) >= 3):
                continue
            lo_f = (float(lo[0]), float(lo[1]), float(lo[2]))
            hi_f = (float(hi[0]), float(hi[1]), float(hi[2]))
            span_xy = max(hi_f[0] - lo_f[0], hi_f[1] - lo_f[1])
            cx = (lo_f[0] + hi_f[0]) * 0.5
            cy = (lo_f[1] + hi_f[1]) * 0.5
            cz = (lo_f[2] + hi_f[2]) * 0.5
            rel = loaded.rel(path) if hasattr(loaded, "rel") else path.name
            items.append({
                "resource": res_name,
                "file": rel,
                "lo": lo_f,
                "hi": hi_f,
                "center": (cx, cy, cz),
                "span_xy": round(span_xy, 1),
                "entities": len(m.get("entities") or ()),
            })
    return items


def _covers(item: dict, pt: tuple[float, float] | tuple[float, float, float], radius: float = 0.0) -> bool:
    lo, hi = item["lo"], item["hi"]
    if not (lo[0] - radius <= pt[0] <= hi[0] + radius and lo[1] - radius <= pt[1] <= hi[1] + radius):
        return False
    if len(pt) >= 3 and not (lo[2] - radius <= pt[2] <= hi[2] + radius):
        return False
    return True


def _pool_note(peak: int, total: int) -> str:
    if peak >= 400:
        return (
            f"MapDataLoadedNode default is ~{DEFAULT_POOL} (vanilla + custom combined). "
            f"{peak} custom ymaps overlap at peak ({total} total); consider `increase_pool_size \"MapDataLoadedNode\" 4000` in server.cfg."
        )
    return (
        f"MapDataLoadedNode default is ~{DEFAULT_POOL} (vanilla + custom combined). "
        f"{peak} custom ymaps overlap at peak ({total} total)."
    )


def _brief_oversized(items: list[dict], full: bool) -> list[dict]:
    big = sorted((x for x in items if x["span_xy"] > OVERSIZED_SPAN), key=lambda x: -x["span_xy"])
    rows = [{"resource": x["resource"], "file": x["file"], "span_xy": x["span_xy"], "entities": x["entities"]} for x in big]
    return rows if full else rows[:10]


def analyze(loaded_by_resource: dict, *, near: list[float] | None = None, radius: float = 0.0,
            limit: int = 12, full: bool = False) -> dict:
    """Count overlapping `.ymap` streaming extents at a point or across the whole server."""
    items = _collect(loaded_by_resource)
    if not items:
        return {
            "ok": True,
            "total_custom_ymaps": 0,
            "peak_loaded_ymaps": 0,
            "hotspots": [],
            "oversized_extents": [],
            "pool_note": _pool_note(0, 0),
        }
    oversized = _brief_oversized(items, full)
    if near is not None:
        if len(near) not in (2, 3):
            raise ForgeError("--near takes x y or x y z", "fivemforge map density <server> --near 215 -810 --radius 40")
        pt = tuple(float(v) for v in near)
        rad = max(0.0, float(radius or 0.0))
        hits = [x for x in items if _covers(x, pt, rad)]
        by_res = dict(Counter(x["resource"] for x in hits).most_common())
        rows = [
            {"resource": x["resource"], "file": x["file"], "span_xy": x["span_xy"], "entities": x["entities"]}
            for x in sorted(hits, key=lambda x: (-x["span_xy"], x["resource"], x["file"]))
        ]
        keep = None if full else max(1, int(limit or 12))
        return {
            "ok": True,
            "point": [round(v, 2) for v in pt],
            "radius": round(rad, 1),
            "loaded_ymaps": len(hits),
            "total_custom_ymaps": len(items),
            "by_resource": by_res,
            "ymaps": rows if keep is None else clip(rows, keep)["items"],
            **({"oversized_extents": oversized} if oversized else {}),
            "pool_note": _pool_note(len(hits), len(items)),
        }

    scored = []
    for probe in items:
        pt = probe["center"]
        hits = [x for x in items if _covers(x, pt, 0.0)]
        scored.append((len(hits), pt, hits))
    scored.sort(key=lambda row: (-row[0], row[1][0], row[1][1]))
    cap = 10**6 if full else max(1, int(limit or 12))
    hotspots: list[dict] = []
    for count, pt, hits in scored:
        if any(math.hypot(pt[0] - h["at"][0], pt[1] - h["at"][1]) < CLUSTER_DIST for h in hotspots):
            continue
        by_res = dict(Counter(x["resource"] for x in hits).most_common(8))
        samples = [f"{x['resource']}/{x['file']}" for x in hits[:6]]
        hotspots.append({
            "at": [round(pt[0], 1), round(pt[1], 1), round(pt[2], 1)],
            "loaded_ymaps": count,
            "resources": by_res,
            "sample_ymaps": samples,
        })
        if len(hotspots) >= cap:
            break
    peak = hotspots[0]["loaded_ymaps"] if hotspots else 0
    return {
        "ok": True,
        "total_custom_ymaps": len(items),
        "peak_loaded_ymaps": peak,
        "hotspots": hotspots,
        "oversized_extents": oversized,
        "pool_note": _pool_note(peak, len(items)),
        "next": "fivemforge map density <server> --near <x> <y> --radius 50 --full",
    }

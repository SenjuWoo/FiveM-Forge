"""Rebuild knowledge/data/vehicle_skeleton.json and the counts in vehicle_dials.json after a game update.

    python -m fivemforge.vehicles.measure <folder> "<game version>"

<folder> holds the .yft of every vehicle of an installed game (fivemforge asset rpf). Out come medians only: where vehicles of a kind have their
bones, which of them collide and with what shape and mass, which hinge how far. No file of the game and no single vehicle can be read back from it.
"""

from __future__ import annotations

import json
import statistics
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .. import rage
from ..util import KNOWLEDGE, load_json
from . import data

# kinds a mesh can be built as -> which vehicles of the game are measured
CLASSES = ("VC_INDUSTRIAL", "VC_COMMERCIAL", "VC_UTILITY", "VC_SERVICE", "VC_MILITARY")
LEAST = {"car": 25, "truck": 25, "bike": 40, "trailer": 40, "boat": 40}  # bones fewer percent of a kind have are left out
JOINTS = ("RotationLimits", "TranslationLimits")


def kind_of(name: str, bones) -> str | None:
    row = data.model(name)
    kind = {"VEHICLE_TYPE_BIKE": "bike", "VEHICLE_TYPE_TRAILER": "trailer", "VEHICLE_TYPE_BOAT": "boat"}.get(row.get("type"))
    if kind or row.get("type") != "VEHICLE_TYPE_CAR" or "wheel_lf" not in bones or "wheel_lr" not in bones:
        return kind
    if "wheel_lm1" in bones or row.get("vehicleClass") in CLASSES:
        return "truck" if "wheel_lm1" in bones else None
    return "car"


def _xyz(node):
    return tuple(float(node.get(k, 0)) for k in "xyz") if node is not None else (0.0, 0.0, 0.0)


def read(xml: Path) -> dict:
    """Bones, box, hinges and physics of one fragment. Geometry is thrown away while reading: these files have millions of numbers."""
    out = {"bones": {}, "limits": {}, "children": []}
    order, tags, path, bounds = [], {}, [], []
    for event, node in ET.iterparse(xml, ("start", "end")):
        if event == "start":
            path.append(node.tag)
            continue
        where = "/".join(path[1:])
        path.pop()
        if where in ("Drawable/BoundingBoxMin", "Drawable/BoundingBoxMax"):
            out.setdefault("box", []).append(_xyz(node))
        elif where == "Drawable/Skeleton/Bones/Item":
            parent = int(node.find("ParentIndex").get("value"))
            up = out["bones"][order[parent]]["pos"] if parent >= 0 else (0, 0, 0)
            name = (node.findtext("Name") or "").lower()
            order.append(name)
            tags[int(node.find("Tag").get("value"))] = name
            out["bones"][name] = {
                "pos": tuple(a + b for a, b in zip(_xyz(node.find("Translation")), up)),
                "parent": order[parent] if parent >= 0 else "",
            }
        elif where.startswith("Drawable/Joints/") and where.split("/")[2] in JOINTS and where.count("/") == 3:
            low, high = _xyz(node.find("Min")), _xyz(node.find("Max"))
            out["limits"].setdefault(tags.get(int(node.find("BoneId").get("value")), "?"), {})[path[-1][0]] = low, high
        elif where == "Physics/LOD1/Archetype/Bounds/Children/Item":
            bounds.append(node.get("type"))
        elif where == "Physics/LOD1/Children/Item":
            out["children"].append((tags.get(int(node.find("BoneTag").get("value")), "?"), float(node.find("PristineMass").get("value"))))
        if node.tag in ("Data", "Data2", "Vertices", "Indices", "Polygons", "Geometries") or where.count("/") <= 1:
            node.clear()
    out["children"] = [(b, m, bounds[i] if i < len(bounds) else "") for i, (b, m) in enumerate(out["children"])]
    return out


def spot(rows, name):
    """(x, axis, y, z) of a bone as parts of the vehicle: y between the axles or between the ends, whichever varies less."""
    found = defaultdict(list)
    for r in rows:
        if name not in r["bones"]:
            continue
        (x, y, z), (lo, hi) = r["bones"][name]["pos"], r["box"]
        found["x"].append(x / max((hi[0] - lo[0]) / 2, 0.01))
        found["z"].append((z - lo[2]) / max(hi[2] - lo[2], 0.01))
        found["box"].append((y - lo[1]) / max(hi[1] - lo[1], 0.01))
        front, rear = (r["bones"].get(b) for b in ("wheel_lf", "wheel_lr"))
        if front and rear and front["pos"][1] - rear["pos"][1] > 0.5:
            found["axle"].append((y - rear["pos"][1]) / (front["pos"][1] - rear["pos"][1]))
    def spread(v):
        return statistics.quantiles(v, n=4)[2] - statistics.quantiles(v, n=4)[0] if len(v) > 3 else 0
    length = statistics.median(r["box"][1][1] - r["box"][0][1] for r in rows)
    base = [r["bones"]["wheel_lf"]["pos"][1] - r["bones"]["wheel_lr"]["pos"][1] for r in rows if {"wheel_lf", "wheel_lr"} <= r["bones"].keys()]
    use = (
        "axle"
        if len(found["axle"]) == len(found["box"]) and spread(found["axle"]) * statistics.median(base) <= spread(found["box"]) * length
        else "box"
    )
    return round(statistics.median(found["x"]), 3), use, round(statistics.median(found[use]), 3), round(statistics.median(found["z"]), 3)


def kind(name: str, rows: list[dict]) -> dict:
    count = Counter(b for r in rows for b in r["bones"])
    usual = {b: n for b, n in count.most_common() if n * 100 >= LEAST[name] * len(rows) and not b.startswith("wheelmesh")}
    def middle(values):
        return round(statistics.median(values), 3)
    size = [middle([r["box"][1][k] - r["box"][0][k] for r in rows]) for k in range(3)]
    out = {
        "vehicles": len(rows),
        "size": dict(zip(("width", "length", "height"), size)),
        # where the point 0, 0, 0 of the file lies: metres above the lowest point of the body, and between its ends
        "origin": {"z": middle([-r["box"][0][2] for r in rows]), "y": middle([-r["box"][0][1] / (r["box"][1][1] - r["box"][0][1]) for r in rows])},
        "bones": {},
        "solid": {},
        "limits": {},
    }
    wheels = [b["pos"][2] for r in rows for n, b in r["bones"].items() if n.startswith("wheel_l")]
    if wheels:
        out["wheel_z"] = middle(wheels)
    for b, n in usual.items():
        parent = Counter(r["bones"][b]["parent"] for r in rows if b in r["bones"]).most_common(1)[0][0]
        out["bones"][b] = [round(100 * n / len(rows)), *spot(rows, b), parent]
    solid = defaultdict(list)
    for r in rows:
        for bone, mass, shape in r["children"]:
            solid[bone].append((mass, shape))
    for b, found in solid.items():
        if b in usual and len(found) * 100 >= 30 * len(rows):
            out["solid"][b] = [round(100 * len(found) / len(rows)), Counter(s for _, s in found).most_common(1)[0][0], middle([m for m, _ in found])]
    for b in usual:
        for sort in "RT":
            found = [r["limits"][b][sort] for r in rows if sort in r["limits"].get(b, {})]
            if len(found) * 2 >= count[b]:
                out["limits"].setdefault(b, {})["turn" if sort == "R" else "slide"] = [
                    [middle([f[i][k] for f in found]) for k in range(3)] for i in (0, 1)
                ]
    return out


def dials(folder: Path, names: list[str]) -> dict[str, list]:
    """dashboardType -> the texture the cars with it draw their gauges into, and how many of them do."""
    found = defaultdict(Counter)
    for name, answer in zip(names, rage.inspect([folder / f"{n}.yft" for n in names])):
        seen = {
            t.lower()
            for m in answer.get("models") or []
            for x in m["materials"]
            for t in x["textures"].values()
            if t and "script_rt" in t.lower() and "dials" in t.lower()
        }
        for t in seen:
            found[data.model(name).get("dashboardType", "")][t] += 1
    return {k: [[t, n] for t, n in v.most_common(2)] for k, v in sorted(found.items()) if k}


def build(folder: Path, game: str) -> dict:
    names = [n for n in data.models() if (folder / f"{n}.yft").is_file()]
    rows = defaultdict(list)
    with tempfile.TemporaryDirectory(prefix="forge-measure-") as td:
        for at in range(0, len(names), 48):
            some = names[at : at + 48]
            files = [Path(td) / f"{n}.yft.xml" for n in some]
            rage.batch([["to-xml", folder / f"{n}.yft", f] for n, f in zip(some, files)])
            with ThreadPoolExecutor(6) as pool:
                for n, r in zip(some, pool.map(lambda f: read(f) if f.is_file() else None, files)):
                    if r and (k := kind_of(n, r["bones"])):
                        rows[k].append(r)
            for f in files:
                f.unlink(missing_ok=True)
    return {
        "source": f"medians over the vehicles of an installed GTA V Legacy {game}",
        "columns": [
            "percent of vehicles",
            "x as a part of half the width",
            "y measured between the axles (axle) or the ends (box)",
            "y, 0 = rear, 1 = front",
            "z, 0 = lowest point of the body, 1 = roof",
            "parent",
        ],
        "kinds": {k: kind(k, rows[k]) for k in LEAST},
    }


def main() -> None:
    folder, game = Path(sys.argv[1]), sys.argv[2]
    out = KNOWLEDGE / "data" / "vehicle_skeleton.json"
    out.write_text(json.dumps(build(folder, game), separators=(",", ":")) + "\n", "utf-8")
    table = load_json(KNOWLEDGE / "data" / "vehicle_dials.json")
    for style, found in dials(folder, [n for n in data.models() if (folder / f"{n}.yft").is_file()]).items():
        if style in table["styles"]:
            table["styles"][style] |= {"texture": found[0][0], "vehicles": found[0][1]}
        else:
            print(f"new style {style}, look at it and describe it: {found}", file=sys.stderr)
    (KNOWLEDGE / "data" / "vehicle_dials.json").write_text(json.dumps(table, indent=1) + "\n", "utf-8")
    print(json.dumps({k: v["vehicles"] for k, v in load_json(out)["kinds"].items()}))


if __name__ == "__main__":
    main()

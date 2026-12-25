"""Rebuild knowledge/data/vehicle_base.json.gz after a game update.

    python -m fivemforge.vehicles.regen <folder> "<game version>"

<folder> holds files extracted from an installed game with their archive paths kept (OpenIV or CodeWalker): every vehicles, handling, carcols,
carvariations and vehiclelayouts*.meta, common/data/dlclist.xml, the global.gxt2 of american_rel and americandlc, and update.rpf's
x64/data/carcols.ymt and carvariations.ymt.

Files are merged the way the game does it: base, then each DLC in dlclist order with its dlc_patch on top; the last definition of a name wins.
"""

from __future__ import annotations

import gzip
import json
import re
import struct
import sys
import tempfile
from collections import Counter
from pathlib import Path

from .. import rage
from ..util import KNOWLEDGE, joaat
from . import metas


def roots(folder: Path):
    """(DLC name, path) of every mounted root, in load order."""
    listed = [
        x.strip("/").split("/")[-1].lower()
        for x in re.findall(r"dlcpacks:/([^<\s]*)", (folder / "update/update.rpf/common/data/dlclist.xml").read_text("utf-8"))
    ]
    first = [p.name.lower() for p in sorted((folder / "x64w.rpf" / "dlcpacks").glob("*"))]
    for part in ("common.rpf", "x64a.rpf", "x64b.rpf", "update/update.rpf/common", "update/update.rpf/x64"):
        yield "", folder / part
    for name in [n for n in first if n not in listed] + listed:
        for part in ("x64w.rpf/dlcpacks", "update/x64/dlcpacks", "update/update.rpf/dlc_patch"):
            yield name, folder / part / name


def every(folder: Path, pattern: str):
    for dlc, root in roots(folder):
        for path in sorted(root.rglob(pattern)) if root.is_dir() else []:
            yield dlc, path


def tables(folder: Path, name: str, models) -> list[metas.Meta]:
    """Every carcols or carvariations file as a tree. The base game's are binary and hold name hashes: give the converter words to match."""
    words = (
        set(models)
        | {f"{i}_{m}_modkit" for i in range(130) for m in models}
        | {
            f"0_{k}"
            for k in (
                "default_modkit",
                "hiend_modkit",
                "sport_modkit",
                "suv_modkit",
                "cvtgeabox_modkit",
                "lowcar_modkit",
                "default_no_lower",
                "bike_modkit",
            )
        }
        | {"10_barbarian_modkit", "251_cuban800_modkit", "312_patriot_modkit", "507_picador_modkit"}
    )
    for _, path in every(folder, "*.meta"):
        if path.name.startswith(("carcols", "carvariations")):
            words |= {w.strip() for w in re.findall(r">([^<>\n]+)<", path.read_text("utf-8", "replace"))}
    out = []
    with tempfile.TemporaryDirectory() as td:
        listed = Path(td) / "names.txt"
        listed.write_text("\n".join(sorted(words)), "utf-8")
        for _, path in every(folder, name + ".*"):
            if path.suffix == ".ymt":
                rage.to_xml(path, Path(td) / "base.xml", names=listed)
                path = Path(td) / "base.xml"
            out.append(metas.load(path))
    return out


def labels(folder: Path) -> dict[int, str]:
    out: dict[int, str] = {}
    for _, path in every(folder, "global.gxt2"):
        d = path.read_bytes()
        for i in range(struct.unpack("<I", d[4:8])[0]):
            key, at = struct.unpack("<II", d[8 + i * 8 : 16 + i * 8])
            out[key] = d[at : d.index(b"\0", at)].decode("utf-8", "replace")
    return out


def tidy(row):
    """Numbers the way the game reads them: its own files hold slips such as 0.-060000, -30.0f and 0.0.201800."""
    for key, value in row.items():
        if isinstance(value, dict):
            tidy(value)
        elif isinstance(value, list):
            for item in value:
                tidy(item) if isinstance(item, dict) else None
        elif key.endswith("@") or key.endswith("=") and re.match(r"[-+]?\d+\.", value):
            row[key] = " ".join(w if metas.is_number(w) else _start(w) for w in value.split())
    return row


def _start(word: str) -> str:
    """The number a broken word starts with, 0 when there is none."""
    m = re.match(r"[-+]?\d+(\.\d*)?", word)
    return metas.fmt(float(m[0])) if m else "0.0"


def squeeze(rows: dict[str, dict]) -> dict:
    """{defaults, rows}: the most common value of every field once, then only what differs. null = the field is absent."""
    order: list[str] = []
    for row in rows.values():
        at = 0
        for key in row:  # a new field goes where the file that introduced it has it
            if key in order:
                at = order.index(key) + 1
            else:
                order.insert(at, key)
                at += 1
    defaults = {key: json.loads(Counter(json.dumps(row.get(key)) for row in rows.values()).most_common(1)[0][0]) for key in order}
    return {"defaults": defaults, "rows": {name: {k: row.get(k) for k in order if row.get(k) != defaults[k]} for name, row in rows.items()}}


def build(folder: Path) -> dict:
    text = labels(folder)
    models: dict[str, dict] = {}
    parents: dict[str, str] = {}
    for dlc, path in every(folder, "vehicles.meta"):
        meta = metas.load(path)
        for item in meta.items("InitDatas"):
            name = item.text_of("modelName").lower()
            models[name] = {**tidy(metas.obj(item)[1]), "modelName": name, "dlc": models[name]["dlc"] if name in models else dlc}
        for item in meta.items("txdRelationships"):
            parents[item.text_of("child").lower()] = item.text_of("parent").lower()
    for row in models.values():
        row["txdParent"] = parents.get(row["txdName"].lower(), "")
        row["label"], row["make"] = (text.get(joaat(row[k]), "") for k in ("gameName", "vehicleMakeName"))

    handling: dict[str, dict] = {}
    for _, path in every(folder, "handling.meta"):
        for item in metas.load(path).items("HandlingData"):
            name = item.text_of("handlingName").upper()
            handling[name] = {**tidy(metas.obj(item)[1]), "handlingName": name}

    variations: dict[str, dict] = {}
    for meta in tables(folder, "carvariations", models):
        for item in meta.items("variationData"):
            sets, plates = item.items("colors"), item.get("plateProbabilities")
            variations[item.text_of("modelName").lower()] = {
                "colors": [" ".join(c.text_of("indices").split()) for c in sets],
                "liveries": max((len(c.items("liveries")) for c in sets), default=0),
                "kits": [k.value for k in item.items("kits")],
                "plates": [f"{p.text_of('Name')}|{p.text_of('Value')}" for p in (plates.items("Probabilities") if plates else [])],
                "light": int(item.text_of("lightSettings") or 255),
                "siren": int(item.text_of("sirenSettings") or 255),
            }

    kits: dict[int, str] = {}
    kit_names: set[str] = set()
    sirens: dict[int, dict] = {}
    lights: dict[int, str] = {}
    parts: set[str] = set()  # first word of every tuning part's name
    for meta in tables(folder, "carcols", models):
        for kit in meta.items("Kits"):
            names_of = [m.text_of("modelName").lower() for m in kit.items("visibleMods") + kit.items("linkMods")]
            parts |= {n.split("_")[0] for n in names_of if n and not n.startswith("hash_")}
        for k in meta.items("Kits"):
            kits.setdefault(int(k.text_of("id")), k.text_of("kitName"))  # an update brings kit 0 again under another name
            kit_names.add(k.text_of("kitName"))
        sirens.update({int(s.text_of("id")): metas.obj(s)[1] for s in meta.items("Sirens")})
        lights.update({int(s.text_of("id")): s.text_of("name") for s in meta.items("Lights")})

    groups = {
        "cover": "VehicleCoverBoundOffsetInfos",
        "explosion": "VehicleExplosionInfos",
        "pov": "POVTuningInfos",
        "scenario": "VehicleScenarioLayoutInfos",
        "driveby": "FirstPersonDriveByLookAroundData",
    }
    names: dict[str, set] = {k: set() for k in [*groups, "other"]}
    layouts: dict[str, list] = {}
    bones: dict[str, str] = {}
    for _, path in every(folder, "vehiclelayouts*.meta"):
        meta = metas.load(path)
        bones.update({s.text_of("Name"): s.text_of("SeatBoneName") for s in meta.items("VehicleSeatInfos")})
        for item in meta.items("VehicleLayoutInfos"):
            seats = [s.get("SeatInfo") for s in item.items("Seats")]
            layouts[item.text_of("Name")] = [bones.get(s.attrs.get("ref", ""), "") for s in seats if s]
        for field in meta.root:
            key = next((k for k, group in groups.items() if group == field.tag), "other")
            names[key] |= {item.text_of("Name") for item in meta.items(field.tag)} - {""}
    return {
        "about": {
            "source": "facts read from the metas of an installed GTA V, merged in load order",
            "newest_dlc": [n for n, _ in roots(folder) if n.startswith("mp") and not n.endswith("g9ec")][-1],
        },
        "models": squeeze(models),
        "handling": squeeze(handling),
        "variations": variations,
        "kits": kits,
        "sirens": sirens,
        "lights": lights,
        "parts": sorted(parts),
        "layouts": layouts,
        "names": {k: sorted(v) for k, v in (names | {"kit": kit_names}).items()},
    }


def main() -> None:
    data = build(Path(sys.argv[1]))
    data["about"]["game"] = sys.argv[2]
    out = KNOWLEDGE / "data" / "vehicle_base.json.gz"
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    out.write_bytes(gzip.compress(raw, 9, mtime=0))
    print(
        json.dumps(
            {
                "models": len(data["models"]["rows"]),
                "handling": len(data["handling"]["rows"]),
                "variations": len(data["variations"]),
                "kits": len(data["kits"]),
                "sirens": len(data["sirens"]),
                "layouts": len(data["layouts"]),
                "bytes": out.stat().st_size,
            }
        )
    )


if __name__ == "__main__":
    main()

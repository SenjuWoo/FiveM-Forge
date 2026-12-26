"""Several maps on one server: what gets in the way of what, and one ymap out of several edits of the same game file.

    conflicts({"resource a": loaded, "resource b": loaded})      # check.Loaded per resource
    merge(vanilla, {"a": edited, "b": edited})                    # CMapData dicts; the result has every removal, move and addition

The game keeps one file per name. When two resources edit the same game ymap, one of them wins as a whole and the props the other had
removed come back.
"""
from __future__ import annotations

import copy
import math
import tempfile
from pathlib import Path

from .. import rage, vanilla as game
from ..util import ForgeError
from . import meta, models

HIDDEN = -2000.0   # height of an entity that has to keep its index
LISTS = ("containerLods", "boxOccluders", "occludeModels", "timeCycleModifiers", "carGenerators")


def read(path) -> dict:
    """A ymap with every field, also those the fast reader leaves out."""
    path = Path(path)
    if not path.is_file():
        raise ForgeError(f"no file {path}", "extract the game's .ymap with CodeWalker or OpenIV and give its path")
    if meta.is_xml(path.read_bytes()):
        m = meta.load(path)
    else:
        with tempfile.TemporaryDirectory(prefix="forge-map-") as td:
            rage.to_xml(path, Path(td) / f"{path.stem}.ymap.xml")
            m = meta.load(Path(td) / f"{path.stem}.ymap.xml")
    if m["_type"] != "CMapData":
        raise ForgeError(f"{path.name} is not a ymap", "give the .ymap itself")
    return m


def drop(m: dict, gone: set) -> None:
    """Take entities out of a map without breaking the links that go by position in the list."""
    rows = m["entities"]
    if m["flags"] & 2:  # other maps point into this list
        for i in gone:
            x, y, _ = rows[i]["position"]
            rows[i]["position"] = (x, y, HIDDEN)
        return
    for i in gone:
        e = rows[i]
        if 0 <= e["parentIndex"] < len(rows) and not e["flags"] & 8:
            rows[e["parentIndex"]]["numChildren"] = max(0, rows[e["parentIndex"]]["numChildren"] - 1)
    keep = [i for i in range(len(rows)) if i not in gone]
    moved = {old: new for new, old in enumerate(keep)}
    m["entities"] = [rows[i] for i in keep]
    for e in m["entities"]:
        if e["parentIndex"] >= 0 and not e["flags"] & 8:
            e["parentIndex"] = moved.get(e["parentIndex"], -1)


# ---- three-way merge --------------------------------------------------------------------------------------------------------

def _same(a: dict, b: dict) -> bool:
    return math.dist(a["position"], b["position"]) < 0.005 and abs(sum(x * y for x, y in zip(a["rotation"], b["rotation"]))) > 0.99999 \
        and a["lodDist"] == b["lodDist"] and a["flags"] == b["flags"] and a["scaleXY"] == b["scaleXY"] and a["scaleZ"] == b["scaleZ"]


def pair_up(base: list, edited: list) -> tuple[dict, list]:
    """({index in base: index in edited}, indices only in edited). The guid survives an edit; where it is missing or repeated, place decides."""
    left: dict = {}
    for i, e in enumerate(edited):
        left.setdefault((meta.name_hash(e["archetypeName"]), e["guid"]), []).append(i)
    pairs = {}
    for exact in (True, False):  # what did not move first, so a copy is never taken for the original
        for i, e in enumerate(base):
            if i in pairs:
                continue
            rows = left.get((meta.name_hash(e["archetypeName"]), e["guid"])) or []
            near = [j for j in rows if math.dist(edited[j]["position"], e["position"]) < 0.01]
            pick = near[0] if near else rows[0] if rows and not exact and e["guid"] else None
            if pick is not None:
                pairs[i] = pick
                rows.remove(pick)
    return pairs, sorted(j for rows in left.values() for j in rows)


def merge(vanilla: dict, edits: dict[str, dict]) -> tuple[dict, dict]:
    """(merged map, report). Every removal and addition counts; when two edits move the same entity the first one wins and is reported."""
    out = copy.deepcopy(vanilla)
    base = vanilla["entities"]
    gone, changed, added, clashes = set(), {}, [], []
    report = {}
    for who, m in edits.items():
        pairs, extra = pair_up(base, m["entities"])
        removed = {i for i in range(len(base)) if i not in pairs}
        sunk = {i for i, j in pairs.items() if m["entities"][j]["position"][2] < HIDDEN / 4 < base[i]["position"][2]}
        moved = {i: j for i, j in pairs.items() if i not in sunk and not _same(base[i], m["entities"][j])}
        for i, j in moved.items():
            if i in changed and not _same(changed[i][1], m["entities"][j]):
                clashes.append(f"{base[i]['archetypeName']} at {[round(c, 1) for c in base[i]['position']]}: {changed[i][0]} and {who} moved it "
                               f"differently, {changed[i][0]} wins")
            changed.setdefault(i, (who, m["entities"][j]))
        gone |= removed | sunk
        back = {j: i for i, j in pairs.items()}
        start = len(base) + len(added)
        place = {j: start + k for k, j in enumerate(extra)}
        for j in extra:
            e = copy.deepcopy(m["entities"][j])
            p = e["parentIndex"]
            if p >= 0 and not e["flags"] & 8:
                e["parentIndex"] = back.get(p, place.get(p, -1))
            added.append(e)
        report[who] = {"removed": len(removed | sunk), "moved": len(moved), "added": len(extra)}
    both = [i for i in changed if i in gone]
    if both:
        clashes.append(f"{len(both)} entities were moved by one edit and removed by another; they are removed")
    for i, (_, e) in changed.items():
        keep = {k: out["entities"][i][k] for k in ("parentIndex", "numChildren")}
        out["entities"][i] = {**copy.deepcopy(e), **keep}
    out["entities"] += added
    drop(out, gone)
    for field in LISTS:
        rows, plain = list(vanilla[field]), [repr(x) for x in vanilla[field]]
        for m in edits.values():
            theirs = [repr(x) for x in m[field]]
            rows = [r for r in rows if repr(r) in theirs or repr(r) not in plain]
            rows += [x for x in m[field] if repr(x) not in plain and x not in rows]
        out[field] = rows
    for m in edits.values():
        out["physicsDictionaries"] += [x for x in m["physicsDictionaries"] if x not in out["physicsDictionaries"]]
    lo = [min(m["streamingExtentsMin"][i] for m in (vanilla, *edits.values())) for i in range(3)]
    hi = [max(m["streamingExtentsMax"][i] for m in (vanilla, *edits.values())) for i in range(3)]
    out["streamingExtentsMin"], out["streamingExtentsMax"] = tuple(lo), tuple(hi)
    lo = [min(m["entitiesExtentsMin"][i] for m in (vanilla, *edits.values())) for i in range(3)]
    hi = [max(m["entitiesExtentsMax"][i] for m in (vanilla, *edits.values())) for i in range(3)]
    out["entitiesExtentsMin"], out["entitiesExtentsMax"] = tuple(lo), tuple(hi)
    for m in edits.values():
        out["contentFlags"] |= m["contentFlags"]
    return out, {"edits": report, "entities": len(out["entities"]), **({"clashes": clashes[:20]} if clashes else {})}


# ---- conflicts between resources ---------------------------------------------------------------------------------------------

def conflicts(resources: dict) -> list[dict]:
    """[{"kind", "what", "in": [resource/file], "effect", "fix"}] for check.Loaded objects by resource name."""
    out = []

    def add(kind, what, where, effect, fix):
        out.append({"kind": kind, "what": what, "in": sorted(set(where)), "effect": effect, "fix": fix})
    for ext, store in (("ymap", "maps"), ("ybn", "bounds"), ("ytyp", "types")):
        by_name: dict = {}
        for r, files in resources.items():
            for stem, (path, _) in getattr(files, store).items():
                by_name.setdefault(stem, []).append((f"{r}/{files.rel(path)}", path))
        shared: dict = {}  # (resources, the file is one of the game): the files both have
        for stem, rows in by_name.items():
            if len(rows) > 1 and len({p.read_bytes() for _, p in rows}) > 1:
                shared.setdefault((frozenset(w.split("/", 1)[0] for w, _ in rows), models.vanilla(ext, stem)), []).append((stem, rows))
        for (_, of_the_game), found in shared.items():
            stem, rows = found[0]
            what = f"{stem}.{ext}" if len(found) == 1 else f"{len(found)} files, {', '.join(f'{s}.{ext}' for s, _ in found[:3])}" + \
                (f" and {len(found) - 3} more" if len(found) > 3 else "")
            others = "" if len(found) == 1 else "; the same for the other files"
            effect = "one of them wins as a whole, which one can differ from player to player"
            where = [w for w, _ in rows]
            if not of_the_game:
                add("same name", what, where, effect, f"rename one of them, inside and outside, with a prefix{others}")
            elif ext == "ymap":
                files_ = " ".join(f'"{p}"' for _, p in rows[:4])
                add("same game map edited", what, where, effect + "; props that the other removed come back",
                    f"fivemforge map merge {files_} --vanilla {'auto' if game.ready() else f'<{stem}.ymap out of the game>'} --out <folder>{others}")
            else:
                add("same game file edited", what, where, effect, f"keep one, or combine the changes by hand in CodeWalker{others}")
    owners: dict = {}
    for r, files in resources.items():
        for path, m in files.types.values():
            for a in m["archetypes"]:
                owners.setdefault(meta.name_hash(a["name"]), []).append((a["name"], f"{r}/{files.rel(path)}"))
    for rows in owners.values():
        places_ = {w for _, w in rows}
        stems = {w.rsplit("/", 1)[1] for w in places_}
        if len(places_) > 1 and len(stems) > 1:
            add("model defined twice", rows[0][0], places_, "the later definition replaces the first, sizes and textures may be those of the other",
                "rename the model in one of them")
    found = []
    for r, files in resources.items():
        for path, m in files.maps.values():
            found += [(e, f"{r}/{files.rel(path)}") for e in m["entities"] if e["_type"] == "CMloInstanceDef"]
    for i, (a, x) in enumerate(found):
        for b, y in found[:i]:  # the parts of one building often share an origin, so only two resources can be in each other's way
            two = x.split("/", 1)[0] != y.split("/", 1)[0] and x.rsplit("/", 1)[1] != y.rsplit("/", 1)[1]
            if two and math.dist(a["position"], b["position"]) < 1.5:
                add("two interiors in one spot", f"{b['archetypeName']} and {a['archetypeName']} at {[round(c, 1) for c in a['position']]}", [x, y],
                    "walls and rooms flicker, the game takes players for being in either", "remove or move one")
    # Also detect .ymt scenario/meta file collisions across resources
    ymts: dict[str, list[tuple[str, Path]]] = {}
    for r, files in resources.items():
        base = files.root
        for p in sorted(base.rglob("*.ymt")):
            if "stream" in p.parts or "stream_enhanced" in p.parts:
                ymts.setdefault(p.name.lower(), []).append((f"{r}/{files.rel(p)}", p))
    for name, rows in ymts.items():
        res_names = {w.split("/", 1)[0] for w, _ in rows}
        if len(res_names) > 1 and len({p.read_bytes() for _, p in rows}) > 1:
            add("same scenario/meta (.ymt)", name, [w for w, _ in rows],
                "only one copy wins; NPCs/scenarios or map metadata from the other vanish",
                "merge or remove the duplicate .ymt in one resource")
    return out


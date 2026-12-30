"""map budget: what an interior costs the players, beside what the interiors of the game cost."""
from __future__ import annotations

from pathlib import Path

from ...util import KNOWLEDGE, ForgeError, load_json
from .. import said

ACTIONS = {"budget": "how heavy an interior is beside those of the game"}
ARGS = []
EXAMPLES = ["fivemforge map budget resources/abc_bar"]
STEPS = ("lighter than half of them", "like most", "heavy: three of four have less", "very heavy: nine of ten have less", "extreme: 99 of 100 have less")
HELP = {"triangles": "give the heaviest models detail levels or fewer triangles (fivemforge guide props)",
        "lights": "one lamp with a wider reach in place of three", "lights with shadow": 'shadows on one lamp a room, "shadows": false on the others',
        "objects": "several small things as one model of your own"}
WHOLE = ("triangles", "lights", "lights with shadow")
TEXTURES = 32 << 20


def verdict(value: float, row: list) -> str:
    return STEPS[sum(value > limit for limit in row)]


def _interior(mlo: dict, of, limits: dict, full: bool) -> dict:
    rows, whole, heavy, foreign = [], dict.fromkeys(WHOLE, 0), {}, 0
    for r in mlo["rooms"][1:]:
        things = [mlo["entities"][k] for k in r["attachedObjects"] if k < len(mlo["entities"])]
        mine = [(e["archetypeName"], d) for e in things if (d := of(e))]
        foreign += len(things) - len(mine)
        counts = {"objects": len(things), "triangles": sum(d.triangles for _, d in mine), "lights": sum(d.lights for _, d in mine),
                  "lights with shadow": sum(d.shadows for _, d in mine)}
        for k in WHOLE:
            whole[k] += counts[k]
        for name, d in mine:
            heavy[name] = heavy.get(name, 0) + d.triangles
        over = {k: verdict(v, limits["room", k]) for k, v in counts.items() if v > limits["room", k][1]}
        rows.append({"room": r["name"], **counts, "portals": r["portalCount"], **({"too_much": over} if over else {})})
    worst = {k for r in rows for k in r.get("too_much", {})} | {k for k, v in whole.items() if v > limits["interior", k][1]}
    rows.sort(key=lambda r: (-len(r.get("too_much", {})), -r["triangles"]))
    out = {"interior": mlo["name"], "whole": {k: {"value": v, "is": verdict(v, limits["interior", k])} for k, v in whole.items()},
           "rooms": rows if full else rows[:12],
           "heaviest_models": [{"model": n, "triangles": t} for n, t in sorted(heavy.items(), key=lambda h: -h[1])[:5]],
           "do": [f"{k}: {HELP[k]}" for k in HELP if k in worst] or ["nothing: it is as light as the interiors of the game"]}
    if len(rows) > len(out["rooms"]):
        out["rooms_not_shown"] = len(rows) - len(out["rooms"])
    if foreign:
        out["not_counted"] = f"triangles and lamps of {foreign} objects whose models are not in this resource"
    return out


def run(a) -> dict:
    from .. import check, drawn, meta
    if len(a.paths) != 1 or not Path(a.paths[0]).exists():
        raise ForgeError("map budget needs a resource with an interior", "the folder that holds its stream files", next=EXAMPLES[0])
    root = Path(a.paths[0])
    found = check.files(root)
    files = check.load(found, root)
    limits = {(per, what): row for per, what, *row in load_json(KNOWLEDGE / "data" / "interior-budgets.json")["rows"]}
    models = {meta.name_hash(n): f for n, f in found.get("ydr", {}).items() if f.suffix == ".ydr"}
    read: dict = {}

    def of(e: dict):
        h = meta.name_hash(e["archetypeName"])
        if h not in read:
            read[h] = drawn.load(models[h]) if h in models else None
        return read[h]
    out = [_interior(i, of, limits, a.full) for _, m in files.types.values() for i in m["archetypes"]
           if i["_type"] == "CMloArchetypeDef" and (not a.interior or a.interior.lower() == str(i["name"]).lower())]
    if not out:
        raise ForgeError(f"no interior{' ' + a.interior if a.interior else ''} in {root.name}", "a readable .ytyp with rooms",
                         next=f"fivemforge map info {said.quoted(root)}")
    folder = root if root.is_dir() else root.parent
    sheets = sorted(((f.stat().st_size, f.name) for f in folder.rglob("*.ytd") if "stream_enhanced" not in f.parts), reverse=True)
    size = sum(s for s, _ in sheets)
    textures = {"files": len(sheets), "megabytes": round(size / (1 << 20), 1)}
    if size > TEXTURES:
        textures["do"] = f"{sheets[0][1]} is the largest: half the size of its pictures (fivemforge asset optimize)"
    return {"interiors": out, "textures": textures, "compared_with": "the 391 interiors of the game (fivemforge data interior-budgets)",
            "not_tested": "frames per second in the game", "next": f"fivemforge map view {said.quoted(root)} --out pictures"}

"""map cut and map occluders: changes to buildings of the game without an interior."""
from __future__ import annotations

from pathlib import Path

from ...registry import arg
from ...util import ForgeError
from .. import said

ACTIONS = {
    "cut": "openings in a building of the game (x y z ... or a json list) or in a model file; --house: the whole house goes",
    "occluders": "what hides things at a place or inside an interior; --out writes the maps of the game without it",
}
ARGS = [arg("--sill", type=float, metavar="M", help="cut: height above the ground, for a window"),
        arg("--house", action="store_true", help="cut: the whole house at x y z goes, near by and from afar, and the ground is closed"),
        arg("--depth", type=float, metavar="M", help="cut: how deep things are taken away (1)")]
EXAMPLES = ["fivemforge map cut 465.2 -1879.4 26 --width 2 --out resources/abc_hole"]
HOUSE = "fivemforge map cut 75 -1970 20.8 --house --out resources/abc_lot"
OCCLUDERS = "fivemforge map occluders 465.2 -1879.4 26"
FILES = (".ydr", ".ydd", ".ybn", ".xml")


def run(a) -> dict:
    return {"cut": _cut, "occluders": _occluders}[a.action](a)


def _cut(a) -> dict:
    from .. import cuts
    if not a.paths:
        raise ForgeError("map cut needs a place: x y z", "several places follow each other, or a json list: "
                         '[{"at": [x, y, z], "width": 1.4, "height": 2.3, "sill": 0.9}]', next=EXAMPLES[0])
    first = Path(a.paths[0])
    size = {"width": a.width or 1.4, "height": a.height or 2.3, "sill": a.sill or 0.0, "depth": a.depth or 1.0}
    if first.suffix.lower() in FILES:
        if not first.is_file():
            raise ForgeError(f"no file {first}", "check the path")
        rows = [{"at": p, "heading": a.heading or 0.0, **size} for p in said.spots(said.numbers(a.paths[1:], EXAMPLES[0]), f"fivemforge map cut {said.quoted(first)} 0 0 0")]
        if not a.out:
            raise ForgeError("map cut needs --out <file>", "the original is never changed", next=f"{said.again(a, *a.paths)} --out cut_{first.name}")
        return cuts.in_file(first, rows, a.out, a.force)
    if a.house:
        return _house(a, cuts)
    if first.suffix.lower() == ".json":
        rows = cuts.read(first, size)
    else:
        rows = [{"at": p, "heading": a.heading, **size} for p in said.spots(said.numbers(a.paths, EXAMPLES[0]), EXAMPLES[0])]
    if not a.out:
        return {"nothing_written": "this is the plan", **cuts.look(rows), "next": f"{said.again(a, *a.paths)} --out resources/abc_hole"}
    from ...commands.mapping import finish
    done = cuts.build(rows, a.out, name=a.name, edition=a.edition or "legacy", keep_xml=a.xml, force=a.force)
    done = finish(done, a.out, f"fivemforge map view {said.quoted(a.out)} --world --out pictures")
    return {**done, "ok": done["ok"] and not done.get("wrong"),
            "try_in_the_game": ["walk or look through the opening", "walk away and look back: it stays open"]}


def _house(a, cuts) -> dict:
    at, _ = said.one_spot(a.paths, None, HOUSE)
    if not a.out:
        return {"nothing_written": "this is the plan", **cuts.look_at_house(at), "next": f"{said.again(a, *at)} --house --out resources/abc_lot"}
    from ...commands.mapping import finish
    done = cuts.house(at, a.out, name=a.name, edition=a.edition or "legacy", keep_xml=a.xml, force=a.force)
    done = finish(done, a.out, f"fivemforge map view {said.quoted(a.out)} --world --out pictures")
    return {**done, "ok": done["ok"] and not done.get("wrong"),
            "try_in_the_game": ["walk over the place: no hole, nothing in the way", "go 200, then 500 m away and look back: the house does not come back"]}


def _occluders(a) -> dict:
    from .. import blind
    if not a.paths:
        raise ForgeError("map occluders needs a place or a resource", "x y z, or the folder of a map with an interior", next=OCCLUDERS)
    source = Path(a.paths[0]) if len(a.paths) == 1 and Path(a.paths[0]).exists() else said.numbers(a.paths, OCCLUDERS)
    done = blind.clear(source, a.out, radius=a.radius, name=a.name, keep_xml=a.xml, force=a.force)
    if not done["found"]:
        return {**({"nothing_written": "there is nothing to change"} if a.out else {}), **done}
    if not a.out:
        return {**done, "next": f"{said.again(a, *a.paths)} --out resources/abc_clear"}
    from ...commands.mapping import finish
    done = finish(done, a.out, f"fivemforge map check {said.quoted(a.out)}")
    return {**done, "ok": done["ok"] and "wrong" not in done, "try_in_the_game": ["stand inside and turn the camera around: nothing vanishes"]}

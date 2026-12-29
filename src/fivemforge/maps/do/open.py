"""map open: an interior somebody walks into from the street, or a room elsewhere with a key press."""
from __future__ import annotations

from pathlib import Path

from ...registry import arg
from ...util import ForgeError, load_json
from .. import said
from ..package import RECORD

ACTIONS = {"open": "an interior behind a wall of the game, entered from the street: x y z before the wall; --instance: a room elsewhere, by key press"}
ARGS = [arg("--heading", type=float, metavar="DEG", help="open/cut/place: where somebody looks who walks out; default: from the nearest wall"),
        arg("--width", type=float, metavar="M", help="open/cut: width of the opening (1.4)"),
        arg("--door", choices=["auto", "none", "single", "double"], help="open: leaves in the doorway (default by width)"),
        arg("--windows", type=int, metavar="N", help="open: windows beside the door"),
        arg("--instance", action="store_true", help="open/place: classic kind, a room under the map entered with a key press at this point"),
        arg("--private", action="store_true", help="open/place: like --instance, and everybody has the room alone")]
EXAMPLES = ["fivemforge map open 465.2 -1879.4 26 --picture wall.png", "fivemforge map open 465.2 -1879.4 26 --out resources/abc_shop"]
SEAMLESS = ["walk in and out: no step, no wall you cannot see",
            "walk away and look back from across the street and from 200 m: the door stays, nothing flickers",
            "stand inside and look out: the street is there"]
BY_KEY = ["press E at the door: you stand in the room; again at its door: you are back in the street"]


def run(a) -> dict:
    from .. import walkin
    if not a.paths:
        raise ForgeError("map open needs a place: x y z", said.STAND, next=EXAMPLES[0])
    how = {"edition": a.edition or "legacy", "keep_xml": a.xml, "force": a.force, "name": a.name}
    if len(a.paths) == 1 and Path(a.paths[0]).is_dir():
        return _again(a.paths[0], how)
    at, heading = said.one_spot(a.paths, a.heading, EXAMPLES[0])
    wish = walkin.Wish(at, a.width or 1.4, a.height or 2.3, heading, a.door or "auto", a.windows or 0, said.size(a.room), a.interior)
    call = said.again(a, *at, heading=heading)
    if a.instance or a.private:
        from .. import elsewhere
        if not a.out:
            raise ForgeError("a room elsewhere needs --out <resource>", "the folder of the resource that is made", next=f"{call} --out resources/abc_room")
        return _finish(elsewhere.build(wish, a.out, private=a.private, **how), a.out, BY_KEY)
    if not a.out:
        return {"nothing_written": "this is the plan", **walkin.look(wish, a.picture, force=a.force), "choices": [
            "the wall is right: run `next`", "another wall: other coordinates, or --heading <where the door looks>",
            "a room elsewhere instead, entered with a key, no change to the building: --instance"], "next": f"{call} --out resources/abc_shop"}
    return _finish(walkin.build(wish, a.out, **how), a.out, SEAMLESS)


def _again(folder: str, how: dict) -> dict:
    """Builds what stands in a folder again, after somebody changed its interior.json."""
    from .. import elsewhere, walkin
    record = load_json(Path(folder) / RECORD) if (Path(folder) / RECORD).is_file() else {}
    if "instance" in record:
        return _finish(elsewhere.rebuild(folder, **how), folder, BY_KEY)
    if "open" in record:
        return _finish(walkin.rebuild(folder, **how), folder, SEAMLESS)
    raise ForgeError(f"{folder} was not made by `map open`", "a place and a new folder: x y z --out <resource>", next=EXAMPLES[1])


def _finish(done: dict, out, tries: list) -> dict:
    from ...commands.mapping import finish
    world = " --world" if tries is SEAMLESS else ""
    done = finish(done, out, f"fivemforge map view {said.quoted(out)}{world} --out pictures")
    return {**done, "ok": done["ok"] and not done.get("wrong"), "try_in_the_game": tries}

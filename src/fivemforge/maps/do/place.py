"""map place: an interior or a model at a place of the city, on the ground, with nothing of the game left standing in it."""
from __future__ import annotations

from pathlib import Path

from ...registry import arg
from ...util import ForgeError, load_json
from .. import said
from ..package import RECORD

ACTIONS = {"place": "an interior or model on the ground at x y z"}
ARGS = [arg("--replace", action="store_true", help="place: the house that stands there goes")]
EXAMPLES = ["fivemforge map place interior.json 205 -935 30.7 --out resources/abc_kiosk"]
FAR = "fivemforge map place interior.json 158 -987.5 30 --instance --out resources/abc_room"


def run(a) -> dict:
    from .. import settle
    how = {"edition": a.edition or "legacy", "keep_xml": a.xml, "force": a.force}
    if len(a.paths) == 1 and (record := Path(a.paths[0]) / RECORD).is_file() and "place" in load_json(record):
        return _finish(settle.rebuild(a.paths[0], **how), a.paths[0])
    if len(a.paths) < 2:
        raise ForgeError("map place needs what and where: an interior.json, the folder of an interior or the name of a model, then x y z",
                         "the point is the middle of it; stand there in the game and copy your coordinates. No interior yet: fivemforge new mlo <name>",
                         next=EXAMPLES[0])
    at, heading = said.one_spot(a.paths[1:], a.heading, EXAMPLES[0], looks_in=False)
    if a.instance or a.private:
        return _elsewhere(a, at, heading)
    s = settle.Settle(a.paths[0], at, heading, a.replace)
    call = said.again(a, a.paths[0], *at, heading=heading)
    if not a.out:
        ways = {"choices": ["it stands here: run `next`", f"a building of the game around it, with a door in its wall: {said.OPEN} --interior {said.quoted(a.paths[0])}",
                            "far away, entered with a key press at this place: --instance, or --private when everybody shall be alone in it"]}
        return {"nothing_written": "this is the plan", **settle.look(s, call), **(ways if a.paths[0].lower().endswith(".json") else {}),
                "next": f"{call} --out resources/abc_place"}
    return _finish(settle.build(s, a.out, name=a.name, call=f"{call} --out {said.quoted(a.out)}", **how), a.out)


def _elsewhere(a, at: tuple, heading: float | None) -> dict:
    """The same interior out of sight, and only its door here: `map open --instance` with this description."""
    from . import open as opened
    if Path(a.paths[0]).suffix.lower() != ".json":
        raise ForgeError("--instance needs the description of an interior", "an interior.json; fivemforge new mlo <name> makes one", next=FAR)
    a.action, a.interior, a.heading, a.paths = "open", a.paths[0], heading, [f"{c:g}" for c in at]
    return opened.run(a)


def _finish(done: dict, out) -> dict:
    from ...commands.mapping import finish
    done = finish(done, out, f"fivemforge map view {said.quoted(out)} --world --out pictures")
    where = {"stands_where": "this answer and the resource say it; `at` in your interior.json stays as you wrote it"} if "door" in done else {}
    return {**done, **where, "ok": done["ok"] and not done.get("wrong"), "try_in_the_game": [
        "walk around it: it stands on the ground, nothing hangs in the air", *(["walk in: no step, nothing of the street inside"] if "door" in done else []),
        *(["go 200, then 500 m away and look back: the old house does not come back", "walk over the place where it stood: no hole"]
          if "new_ground_m2" in done["changed"] or "from_afar" in done["changed"] else [])]}

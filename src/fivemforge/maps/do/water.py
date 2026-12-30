"""map water: a pool, a pond, a flooded room."""
from __future__ import annotations

import re
from pathlib import Path

from ...registry import arg
from ...util import ForgeError
from .. import said

ACTIONS = {"water": "a pool at x y and the height of its surface"}
ARGS = [arg("--pool", metavar="WxD", help="water: metres west to east x south to north")]
EXAMPLES = ["fivemforge map water -1500 120 55.2 --pool 12x6 --out resources/abc_water"]


def run(a) -> dict:
    from .. import water
    if len(a.paths) == 1 and (Path(a.paths[0]) / water.NOTE).is_file():   # its water.json was edited
        out, more = a.out or a.paths[0], []
    else:
        spot, size = _numbers(a.paths), re.fullmatch(r"\s*(\d+\.?\d*)\s*[xX*]\s*(\d+\.?\d*)\s*", a.pool or "")
        if len(spot) != 3 or not size or not a.out:
            raise ForgeError("map water needs x y and the height of the surface, --pool and --out",
                             "stand at the edge of the pool and copy your coordinates; the height is where the water shall end", next=EXAMPLES[0])
        out, more = a.out, [{"at": spot, "size": [float(size[1]), float(size[2])]}]
    return {**water.make(out, more, a.force), "out": str(out),
            "good_to_know": ["edges are whole metres along the axes of the map: let it reach into the walls of the pool",
                             "only one resource of a server can load a list of water: put every area into this one",
                             "the ground of the game stays closed: the basin comes from a map of yours, or stand it on the ground"],
            "not_tested": "seeing it in the game, above all inside of an interior",
            "try_in_the_game": ["jump in: you swim", "stop the resource: the water is gone"],
            "next": f"fivemforge check {said.quoted(out)}"}


def _numbers(words) -> list[float]:
    try:
        return [float(w) for w in " ".join(map(str, words)).replace(",", " ").split()]
    except ValueError:
        return []

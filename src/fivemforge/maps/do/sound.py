"""map occlusion: how the rooms of an interior sound, and what is heard through its walls and doors."""
from __future__ import annotations

from pathlib import Path

from ...registry import arg
from ...util import ForgeError
from .. import said

ACTIONS = {"occlusion": "echo of the rooms, the street muffled by walls"}
ARGS = [arg("--sounds-like", metavar="KIND", help="occlusion: dry, room, shop, office, garage, hall (by size)")]
EXAMPLES = ["fivemforge map occlusion resources/abc_bar"]


def run(a) -> dict:
    from ...audio import rooms
    if len(a.paths) != 1 or not Path(a.paths[0]).is_dir():
        raise ForgeError("map occlusion needs the folder of an interior", "the resource `map mlo` wrote, or any with a readable .ytyp and .ymap", next=EXAMPLES[0])
    return {**rooms.room(Path(a.paths[0]), a.sounds_like), "not_tested": "hearing it in the game",
            "try_in_the_game": ["stand inside with the door shut: the street is quiet; open it: louder",
                                "fire a shot in the largest and in the smallest room: another echo"],
            "next": f"fivemforge map check {said.quoted(a.paths[0])}"}

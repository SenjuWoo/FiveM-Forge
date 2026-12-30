"""map kinds: the rooms, buildings and styles `map mlo --kind` can furnish."""
from __future__ import annotations

from ...registry import arg

ACTIONS = {"kinds": "rooms, buildings and styles for --kind"}
ARGS = [arg("--kind", metavar="NAME", dest="room_kind", help="mlo: a furnished room or building by name"),
        arg("--style", metavar="NAME", help="mlo --kind: map kinds lists them"),
        arg("--wear", type=float, metavar="0-1", help="mlo --kind: 0 new, 0.5 used, 1 filthy")]
ARGS.append(arg("--from", metavar="FILE", dest="brought", help="mlo: your own model; without --out it says which rooms it finds"))
EXAMPLES = ["fivemforge map mlo --from house.glb --picture rooms.png", "fivemforge map mlo --kind bar --style retro --name abc_bar --out resources/abc_bar"]


def run(a) -> dict:
    from .. import ready
    return ready.listing(" ".join(a.paths) or None)

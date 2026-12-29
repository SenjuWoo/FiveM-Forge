"""optimize: what a resource costs, in numbers a person understands."""
from __future__ import annotations

from .. import optimize as opt
from ..registry import arg, command
from .testing import FRAMEWORK_ARG, LIB_ARG


@command(
    "optimize",
    "What a resource costs players and the server: what its loops do each second, and its three most expensive places",
    "code",
    args=[
        arg("path", help="resource folder or server folder"),
        arg("--edition", choices=["legacy", "enhanced", "both"], default="legacy", help="target edition (default legacy)"),
        arg("--deep", action="store_true", help="also run a folder of many resources, and look into every model"),
        arg("--limit", type=int, default=20, metavar="N", help="how many of the other findings to show (default 20)"),
        FRAMEWORK_ARG, LIB_ARG,
    ],
    examples=[
        "fivemforge optimize resources/my_shop",
        "fivemforge optimize resources/[cars]/pack --deep",
        "fivemforge optimize server_folder --edition both",
    ],
    notes="It runs the resource with one player in the test engine, first far away from everything, then at each of its places, and counts. "
    "Shrink textures: `asset optimize`. Lighter models for far away: `asset lod`. Numbers and what to do: `fivemforge guide optimization`.",
)
def optimize(a) -> dict:
    return opt.look(a.path, edition=a.edition, deep=a.deep, limit=a.limit, libs=a.lib, framework=a.framework)

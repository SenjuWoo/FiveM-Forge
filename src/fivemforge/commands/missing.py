"""missing: is a new car, item or job everywhere this server needs it."""
from __future__ import annotations

from .. import missing
from ..registry import arg, command


@command(
    "missing",
    "Was a new car, item, weapon, job, gang or emote forgotten somewhere? Compares it with the others of this server: shop, staff menu, pictures, phone",
    "server",
    args=[
        arg("name", help="the name in the code; for a car its model, or the resource that brings it"),
        arg("server", nargs="?", default=".", help="server or resources folder; without it the folder you are in"),
        arg("--kind", choices=missing.KINDS, help="what it is, when no list of the server knows it yet"),
        arg("--like", default="", metavar="A,B,C", help="compare with these, three or more: for what stands in no list, such as items in a database, clothes, houses"),
        arg("--full", action="store_true", help="show every place"),
    ],
    examples=["fivemforge missing mycar .", "fivemforge missing lockpick C:/server", "fivemforge missing florist . --kind jobs", "fivemforge missing tea . --like bread,water,cola"],
    notes="Exit 1: it is missing somewhere; `like` shows how another one stands there. Lists that a script builds from another list need nothing.",
)
def missing_command(a) -> dict:
    return missing.run(a.server, a.name, a.kind, a.full, a.like)

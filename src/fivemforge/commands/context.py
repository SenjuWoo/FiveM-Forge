"""Compact cross-resource edit context."""
from __future__ import annotations

from ..context import KINDS, inspect
from ..registry import arg, command
from ..util import shell_word


@command(
    "context",
    "Find definitions, callers and resources affected by a change, with file and line",
    "code",
    args=[
        arg("path", help="server, resources folder or one resource"),
        arg("query", nargs="?", help="part of a symbol, or an exact resource name for its direct impact"),
        arg("--resource", metavar="NAME", help="scan only this resource, excluding external callers"),
        arg("--kind", choices=KINDS, help="restrict results to one kind of symbol"),
        arg("--exact", action="store_true", help="match a whole symbol, even if a resource has the same name"),
        arg("--limit", type=int, metavar="N", help="show at most N rows per list"),
        arg("--offset", type=int, default=0, metavar="N", help="skip N matching locations, keeping totals and related resources"),
        arg("--full", action="store_true", help="show every matching location"),
    ],
    examples=[
        "fivemforge context . shop:buy",
        "fivemforge context resources my_shop",
        "fivemforge context . --resource my_shop --kind callback",
    ],
    notes="Static names only. Matches are review candidates. --resource narrows the scan, not just the results.",
)
def context(a) -> dict:
    r = inspect(a.path, a.query, resource=a.resource, kind=a.kind, exact=a.exact, limit=a.limit, full=a.full, offset=a.offset)
    if a.query and not r["matches"]["total"]:
        r["note"] = "no script here has this name as text: try a part of it, leave out --kind and --exact, or give the folder of the whole server; a name put together while running is not found"
        r["next"] = [f"fivemforge context {shell_word(a.path)}"]
    return r

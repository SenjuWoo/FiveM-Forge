"""catalog: unified server index (items, vehicles, weapons, jobs, gangs, emotes, sounds, clothing, maps) and consistency doctor."""
from __future__ import annotations

from .. import catalog as cat
from ..registry import arg, command

KINDS = ("summary", "items", "vehicles", "weapons", "jobs", "gangs", "peds", "blips", "emotes", "clothing", "maps", "sounds", "all")


@command(
    "catalog",
    "Index a server's items, vehicles, weapons, jobs, peds, blips, emotes, clothing, maps, sounds",
    "server",
    args=[
        arg("path", nargs="?", default=".", help="server or resources folder"),
        arg("kind", nargs="?", default="summary", choices=list(KINDS), help="what to list (default summary)"),
        arg("query", nargs="*", help="optional search words"),
        arg("--check", action="store_true", help="run cross-resource consistency checks"),
        arg("--out", metavar="PNG", help="items/peds: save a labeled contact sheet PNG"),
        arg("--range", dest="item_range", metavar="A-B", help="items/peds sheet slice"),
        arg("--limit", type=int, metavar="N", help="most rows; default: up to 30 that fit in 8 KB"),
        arg("--full", action="store_true", help="show all rows or findings"),
        arg("--force", action="store_true", help="--out: write over a picture the forge did not make"),
    ],
    examples=[
        "fivemforge catalog .",
        "fivemforge catalog . items lockpick",
        "fivemforge catalog . peds",
        "fivemforge catalog . blips",
        "fivemforge catalog . emotes wave",
        "fivemforge catalog . --check",
    ],
    notes="Reads optional server-root .fivemforge.json for custom catalog paths, mirrors and build number.",
)
def catalog_command(a) -> dict:
    return cat.run_catalog(
        a.path,
        kind=a.kind,
        query=" ".join(a.query or ()),
        check_all=a.check,
        out=a.out,
        item_range=a.item_range,
        limit=a.limit,
        full=a.full,
        force=a.force,
    )

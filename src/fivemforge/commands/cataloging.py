"""catalog: unified server index (items, vehicles, weapons, jobs, gangs, emotes, sounds, clothing, maps) and consistency doctor."""
from __future__ import annotations

from pathlib import Path

from .. import catalog as cat
from ..registry import arg, command
from ..util import ForgeError, shell_word

KINDS = ("summary", "items", "vehicles", "weapons", "jobs", "gangs", "peds", "blips", "emotes", "clothing", "maps", "sounds", "all")


@command(
    "catalog",
    "Index a server's items, vehicles, weapons, jobs, peds, blips, emotes, clothing, maps, sounds",
    "server",
    args=[
        arg("path", nargs="?", default=".", help="server or resources folder; without it the folder you are in"),
        arg("kind", nargs="?", default="summary", help=f"what to list: {', '.join(KINDS)} (default summary)"),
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
        "fivemforge catalog items bread",
        "fivemforge catalog . peds",
        "fivemforge catalog . blips",
        "fivemforge catalog . emotes wave",
        "fivemforge catalog . --check",
    ],
    notes="Reads optional server-root .fivemforge.json for custom catalog paths, mirrors and build number.",
)
def catalog_command(a) -> dict:
    path, kind, query = _said(a.path, a.kind, list(a.query or ()))
    return cat.run_catalog(
        path,
        kind=kind,
        query=" ".join(query),
        check_all=a.check,
        out=a.out,
        item_range=a.item_range,
        limit=a.limit,
        full=a.full,
        force=a.force,
    )


def _said(path: str, kind: str, query: list[str]) -> tuple[str, str, list[str]]:
    """`catalog items bread` means the folder one stands in: a kind in the place of the path, when no such folder is there."""
    if path.lower() in KINDS and not Path(path).exists():
        query = ([] if kind == "summary" and not query else [kind]) + query
        path, kind = ".", path
    if kind.lower() not in KINDS:
        words = " ".join([kind, *query])
        raise ForgeError(f"{kind!r} is not something to list", f"the kinds are {', '.join(KINDS)}; the words to look for come after the kind",
                         next=f"fivemforge catalog {shell_word(path)} items {shell_word(words)}")
    return path, kind.lower(), query

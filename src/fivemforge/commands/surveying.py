"""survey: get to know a server or a pack of resources before changing it."""
from __future__ import annotations

from pathlib import Path

from ..registry import arg, command
from ..resources import locate
from ..util import ForgeError


@command("survey", "Get to know an existing server or an unknown framework: core, start order, tables, settings, routing buckets, clashes", "server",
         args=[arg("path", nargs="?", default=".", help="server folder, resources folder or one resource"),
               arg("--resource", metavar="NAME", help="everything about one resource and its neighbours"),
               arg("--event", metavar="NAME", help="who sends and who handles an event"),
               arg("--table", metavar="NAME", help="who creates, writes and reads a database table, and its columns"),
               arg("--clashes", action="store_true", help="only the clashes, all of them"),
               arg("--cfg", metavar="FILE", help="the server.cfg, when it is somewhere else"),
               arg("--map", metavar="FILE", help="write all of it as a Markdown file for whoever works here next; its notes stay on the next run"),
               arg("--force", action="store_true", help="--map: overwrite a file this command did not write"),
               arg("--full", action="store_true", help="every resource with its facts, every table, export and range")],
         examples=["fivemforge survey C:/server", "fivemforge survey C:/server --resource qb-shops", "fivemforge survey . --event esx:playerLoaded",
                   "fivemforge survey C:/server --map C:/server/MAP.md"],
         notes="Reads files only. Names built at runtime (event names in variables, computed exports) are not seen. A framework nobody documented: "
               "fivemforge guide custom-framework")
def survey(a) -> dict:
    try:
        return _survey(a)
    except FileNotFoundError as e:
        raise ForgeError(f"{e.filename} disappeared while it was read", "another program works in this folder: run it again, or name temporary folders in "
                         '"ignore_dirs" of .fivemforge.json') from e


def _survey(a) -> dict:
    from ..overview import Survey, cfg_of
    root, found = locate(a.path)
    if a.cfg and not Path(a.cfg).is_file():
        raise ForgeError(f"no such file: {a.cfg}", "give the path of the server.cfg")
    seen = Survey(root, found, Path(a.cfg) if a.cfg else cfg_of(root))
    if a.event:
        return seen.event(a.event)
    if a.table:
        return seen.table(a.table)
    if a.resource:
        return seen.resource(a.resource)
    if a.clashes:
        return seen.clashes()
    if a.map:
        return seen.write_map(Path(a.map), a.force)
    return seen.overview(a.full)

"""compare: what a new version lost against the old one."""
from __future__ import annotations

import tempfile
from pathlib import Path

from .. import oldstate, versions
from ..frameworks import FRAMEWORKS
from ..registry import arg, command
from ..resources import find_resources
from ..util import ForgeError


@command(
    "compare",
    "What a new version lost against the old one: commands, keys, exports, events, callbacks, tables, settings, and what still uses them",
    "code",
    args=[
        arg("path", nargs="?", default=".", help="the new version: a resource, a resources folder or a server folder"),
        arg("--old", metavar="FOLDER | COMMIT", help="the old version: its folder, or a commit, branch or tag of the repository the new one lies in"),
        arg("--seconds", type=float, default=10, metavar="S", help="virtual seconds after the player joined (default 10)"),
        arg("--framework", choices=[*FRAMEWORKS, "none"], help="start this framework before both; left out: the one of the server or of the dependencies"),
        arg("--lib", action="append", default=[], metavar="DIR", help="folder with dependencies; repeat it"),
        arg("--full", action="store_true", help="every row of a long list"),
        arg("--timeout", type=float, default=300, metavar="S"),
    ],
    examples=["fivemforge compare resources/[local]/shop --old HEAD~1", "fivemforge compare new/shop --old old/shop", "fivemforge compare . --old v1.0"],
    notes="Before every rewrite, clean-up and upload. Both versions start in the simulator, the old one twice, so that random plates and ids do not count. "
          "`first` holds what is broken now: gone, and still used. Exit 1 when something is gone.",
)
def compare(a) -> dict:
    new = Path(a.path).resolve()
    if not new.is_dir():
        raise ForgeError(f"no such folder: {a.path}", "give the folder of the new version")
    if not a.old:
        raise ForgeError("compare with what?", "--old takes the folder of the old version, or a commit: --old HEAD~1", next=f'fivemforge compare "{a.path}" --old HEAD~1')
    folder = Path(a.old)
    if folder.is_dir():
        if folder.resolve() == new:
            raise ForgeError("both are the same folder", "--old takes the old version")
        if not find_resources(folder.resolve()):
            raise ForgeError(f"no resource in {a.old}", "a resource has a fxmanifest.lua")
        return versions.compare(new, folder.resolve(), a, a.old)
    with tempfile.TemporaryDirectory(prefix="forge-old-") as td:
        return versions.compare(new, oldstate.of_commit(new, a.old, Path(td)), a, a.old)

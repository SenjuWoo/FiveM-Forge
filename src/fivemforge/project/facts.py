"""The part of FORGE.md that the forge knows by itself: what kind of project it is, what belongs to whom, how to test and how to upload."""
from __future__ import annotations

import re
from pathlib import Path

from .. import survey
from ..resources import Resource, find_resources
from ..server import cfg, changes, connections, deploys
from ..server.scope import without_ignored
from ..util import ForgeError

FRAMEWORKS = {"es_extended": "ESX", "qb-core": "QBCore", "qbx_core": "Qbox", "ox_core": "ox_core"}
SHOWN = 25


def resources_of(root: Path) -> list[Resource]:
    return without_ignored(root, find_resources(root / "resources" if (root / "resources").is_dir() else root))[0]


def _names(rows) -> str:
    rows = sorted(rows)
    return ", ".join(f"`{x}`" for x in rows[:SHOWN]) + (f" and {len(rows) - SHOWN} more" if len(rows) > SHOWN else "") if rows else "none"


def connected(root: Path) -> str:
    """The name of the server at a hoster. It can be an address, when nobody gave it a name."""
    data = connections.read(root)
    names = list(data["connections"])
    return data.get("active") if data.get("active") in names else names[0] if names else ""


def _git(root: Path) -> bool:
    try:
        changes.git(root, "rev-parse", "--git-dir")
        return True
    except ForgeError:
        return False


def text(root: Path) -> str:
    found = resources_of(root)
    roles = survey.roles(found)
    known = {r.name for r in found if survey.ROLE.get(r.name.lower())}
    locked = {r.name for r in found if ".fxap" in r.files or any(f.endswith(".fxap") for f in r.files)}
    own = {r.name for r in found} - known - locked
    where, git = connected(root), _git(root)
    tests = sorted({p.parent.relative_to(root).as_posix() for r in found if r.name in own for p in r.path.glob("tests/*_spec.lua")})
    lines = ["## What it is", "", f"- {len(found)} resource{'s' * (len(found) != 1)}" + (" in `resources/`" if (root / "resources").is_dir() else "")]
    for role, value in roles.items():
        names = [value] if isinstance(value, str) else value
        lines.append(f"- {role}: " + ", ".join(f"{n} ({FRAMEWORKS[n.split(' ')[0]]})" if n.split(" ")[0] in FRAMEWORKS else n for n in names))
    lines += [f"- made for this server or without a known origin: {_names(own)}",
              f"- of others, better changed by an update than by hand: {_names(known)}"]
    if locked:
        lines.append(f"- encrypted, only their settings can be changed: {_names(locked)}")
    if (root / "server.cfg").is_file() and (build := cfg.parse(root).value("sv_enforceGameBuild")):
        lines.append(f"- game build {build}")
    lines += ["", "## How to test", "", "```", "fivemforge check <resource>          errors must be 0", *_tests(root, tests)]
    if (root / "server.cfg").is_file():
        lines += ["fivemforge boot .                    the whole server without the game", "fivemforge dev .                     save a file, and see its errors"]
    lines += ["```", "", "## How to upload", "", *_upload(where, git)]
    return "\n".join(lines)


def _tests(root: Path, tests: list[str]) -> list[str]:
    if not tests:
        return ["fivemforge test <resource>           nothing here has tests yet: fivemforge guide testing"]
    lines = [f"fivemforge test {_quoted(t.rsplit('/', 1)[0])}" for t in tests[:6]]
    return lines + ([f"fivemforge test .                     {len(tests) - 6} more resources have tests"] if len(tests) > 6 else [])


def _quoted(path: str) -> str:
    return f'"{path}"' if re.search(r"[\s\[\]()]", path) else path


def _upload(where: str, git: bool) -> list[str]:
    if not git:
        return ["This folder is not under git yet, so nothing knows what changed: `git init`, then a first commit."]
    if not where:
        return ["No server at a hoster is saved here: `fivemforge host connect user@host --base /resources`."]
    return [f"Server `{'main' if re.search('[@.:]', where) else where}`. Change it here first, never by hand on the server.", "", "```",
            "fivemforge host sync --all           before you begin: what somebody changed on the server; --apply takes it in",
            "git commit                           only what is committed goes up", "fivemforge host sync --all           once more before the upload",
            "fivemforge host plan                 can it go up while people play?", "fivemforge host push                 or: host push --live",
            "fivemforge host test ok              when somebody has seen it in the game", "fivemforge host rollback             the way back", "```"]


def waiting(root: Path) -> dict:
    """What lies here and not on the server, from the records of the uploads."""
    where = connected(root)
    if not where or not _git(root):
        return {}
    out: dict = {"server": where}
    if past := deploys.history(root, where):
        out["last_upload"] = past[0].shown()
    try:
        ch = changes.read(root, deploys.since_for(root, where))
    except ForgeError as e:
        return {**out, "note": str(e)}
    if ch.files or ch.deleted:
        out["waits_for_upload"] = {"files": len(ch.files) + len(ch.deleted), "resources": ch.resources()[:12]}
    if ch.uncommitted:
        out["not_committed"] = len(ch.uncommitted)
    return out

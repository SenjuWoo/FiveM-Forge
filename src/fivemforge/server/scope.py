"""Which resources of a server the catalogs look at, and for which game build.

    s = scope.of(path)          a server, its resources folder, a category or one resource
    s.resources                 without the folders under "ignore_dirs" of .fivemforge.json
    s.build_for(option)         option, "build" of .fivemforge.json, sv_enforceGameBuild, or None when nothing says it
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from ..resources import Resource, find_resources, is_resource
from ..util import ForgeError
from . import cfg, changes, startup


@dataclass
class Scope:
    server: Path          # the server folder, or the folder asked for when it lies in none
    root: Path            # where its resources are
    profile: dict
    resources: list[Resource] = field(default_factory=list)

    @property
    def has_cfg(self) -> bool:
        return (self.server / "server.cfg").is_file()

    @cached_property
    def started(self) -> list[Resource]:
        """In the order server.cfg starts them; empty without one."""
        if not self.has_cfg:
            return []
        mine = {r.path for r in self.resources}
        return [r for r in startup.read(self.server, find_resources(self.root)).order if r.path in mine]

    def build_for(self, option: int | None = None) -> int | None:
        if option is not None:
            return option
        named = self.profile.get("build")
        if named is not None:
            if isinstance(named, bool) or not str(named).isdigit():
                raise ForgeError(f'"build" in .fivemforge.json is {named!r}, no game build', '"build": 3570, or leave it out: sv_enforceGameBuild counts then',
                                 next="fivemforge data game-builds")
            return int(named)
        value = cfg.parse(self.server).value("sv_enforceGameBuild") if self.has_cfg else ""
        return cfg.game_build(value) if value else None


def _ignored(profile: dict) -> list[str]:
    dirs = profile.get("ignore_dirs") or []
    if not isinstance(dirs, list) or not all(isinstance(x, str) for x in dirs):
        raise ForgeError('"ignore_dirs" in .fivemforge.json is no list of folders', '"ignore_dirs": ["resources/[old]"]')
    return [x for x in dirs if x.strip()]


def _rel(folder: Path, server: Path) -> set[str]:
    rel = folder.relative_to(server).as_posix() if server in folder.parents else folder.name
    return {rel, rel.removeprefix("resources/")}


def without_ignored(asked: Path, found: list[Resource]) -> tuple[list[Resource], list[str]]:
    """(resources that count, names left out) by "ignore_dirs" of the project's .fivemforge.json.

    A folder a person names counts, also when it lies in an ignored one: the list is for a look at the whole server.
    """
    asked = asked.resolve()
    server = next((f for f in (asked, *asked.parents) if (f / ".fivemforge.json").is_file()), None)
    ignored = _ignored(changes.profile(server)) if server else []
    if not ignored or (asked != server and any(changes.owned(x, ignored) for x in _rel(asked, server))):
        return found, []
    out = {r.path: r.name for r in found if any(changes.owned(x, ignored) for x in _rel(r.path, server))}
    return [r for r in found if r.path not in out], sorted(out.values())


def of(path) -> Scope:
    p = Path(path)
    if not p.exists():
        raise ForgeError(f"no server or resources folder {p}", "check the path")
    if not p.is_dir():
        raise ForgeError(f"{p} is a file", "give a server, resources or resource folder")
    p = p.resolve()
    server = p if (p / "resources").is_dir() and not is_resource(p) else (startup.server_of(p) or p)
    root = server / "resources" if (server / "resources").is_dir() and not is_resource(server) else p
    profile = next((d for f in dict.fromkeys((p, server)) if (d := changes.profile(f))), {})
    ignored = _ignored(profile)

    found = [r for r in find_resources(root) if not any(changes.owned(x, ignored) for x in _rel(r.path, server))]
    return Scope(server, root, profile, found)

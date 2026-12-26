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

    def out(r: Resource) -> bool:
        rel = r.path.relative_to(server).as_posix() if server in r.path.parents else r.path.name
        return any(changes.owned(x, ignored) for x in {rel, rel.removeprefix("resources/")})

    found = [r for r in find_resources(root) if not out(r)]
    return Scope(server, root, profile, found)

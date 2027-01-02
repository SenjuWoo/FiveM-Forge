"""What a server folder starts, and with which settings: its server.cfg as the simulator replays it.

`ensure` starts the dependencies a manifest declares first; one that is not there keeps the resource from starting. A resource reads
its settings when it starts, so the lines keep their order. Values of secrets never leave this module.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..resources import Resource, find_resources
from . import cfg, settings

RIGHTS = ("add_ace", "remove_ace", "add_principal", "remove_principal")
HIDDEN = "hidden"


@dataclass
class Startup:
    server: Path
    order: list[Resource] = field(default_factory=list)            # as they start
    lines: list[list[str]] = field(default_factory=list)           # for World:startup in sim/host.lua
    lacking: list[tuple[str, str]] = field(default_factory=list)   # (resource, declared dependency that is not in the server)

    def convars(self) -> dict[str, dict[str, str]]:
        """{"set": {name: value}, "setr": ...}: what the server.cfg says to resources, without the settings of the server itself."""
        out: dict[str, dict[str, str]] = {"set": {}, "setr": {}}
        for x in self.lines:
            if x[0] in cfg.SETTERS and x[1].lower() not in cfg.facts()["by_lower"]:
                out["setr" if x[0] == "setr" else "set"][x[1]] = x[2]
        return out


def server_of(path: Path) -> Path | None:
    """The server folder a path lies in: the one with server.cfg beside the resources folder above it, or the folder itself."""
    path = Path(path).resolve()
    if (path / "server.cfg").is_file():
        return path
    return next((d.parent for d in (path, *path.parents) if d.name == "resources" and (d.parent / "server.cfg").is_file()), None)


def _harmless(name: str, value: str) -> str:
    if not cfg.is_secret(name, value):
        return value
    web = re.match(r"https?://[^/]+/", value)
    return (web[0] if web else "") + HIDDEN


def members(server: Path, found: list[Resource], name: str) -> list[Resource]:
    """The resources a line such as `ensure name` or `ensure [folder]` means."""
    if re.fullmatch(r"\[.*\]", name):
        root = (server / "resources" if (server / "resources").is_dir() else server).resolve()      # some keep only the resources in git
        return [r for r in found if root in r.path.parents and name in r.path.relative_to(root).parts]
    return ([r for r in found if r.name == name] or [r for r in found if r.manifest_path and name in r.manifest.values("provide")])[:1]


def only_empty(server: Path, text: str) -> bool:
    """`ensure [local]` while nothing lies in that folder yet: the server calls it missing, and nothing is wrong."""
    name = re.search(r"Couldn't find resource category (\[[^\]]+\])", text)
    at = [d for d in (server / "resources").rglob("[[]*") if name and d.name == name[1]] if name else []
    return bool(at) and not any(find_resources(d) for d in at)


def declared(r: Resource) -> list[str]:
    """The resources without which the server refuses to start this one."""
    names = [*r.manifest.values("dependency"), *r.manifest.values("dependencie")] if r.manifest_path else []
    return [d for d in dict.fromkeys(names) if not d.startswith("/") and d not in cfg.SYSTEM_RESOURCES]


def read(server: Path, found: list[Resource]) -> Startup:
    out, by, seen = Startup(server), {}, set()
    for r in found:
        by.setdefault(r.name, r)
    for r in found:
        for p in r.manifest.values("provide") if r.manifest_path else []:
            by.setdefault(p, r)

    def start(r: Resource) -> None:
        if r.name in seen:
            return
        seen.add(r.name)
        for d in declared(r):
            if d in by:
                start(by[d])
            else:
                out.lacking.append((r.name, d))
        out.order.append(r)
        out.lines.append(["start", r.name])

    if settings(server)["edition"] == "enhanced":
        out.lines.append(["set", "gamename", "gta5enhanced"])
    for x in cfg.parse(server, resources=by).lines:
        name = x.name.lower()
        if x.convar:
            if x.convar[0].lower() != "mysql_connection_string":  # the simulator has a database of its own
                out.lines.append([name if name in cfg.SETTERS else "set", x.convar[0], _harmless(*x.convar)])
        elif name in ("ensure", "start") and x.args:
            for r in members(server, found, x.args[0]):
                start(r)
        elif name in RIGHTS:
            out.lines.append([name, *x.args])
    return out

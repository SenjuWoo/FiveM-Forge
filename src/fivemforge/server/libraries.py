"""`server add`: libraries a server lacks, with everything they need, their start lines and their rights.

The copies come from the pinned sets in frameworks.py. Nothing that is there already is touched, and server.cfg keeps every line it has.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .. import frameworks
from ..resources import find_resources
from ..util import ForgeError, read_text, write_text
from . import cfg, quote, save_settings, settings, startup

IGNORE = shutil.ignore_patterns(".git*", ".commit", ".vscode", ".editorconfig", "node_modules")
CFX = "libs/cfx/[managers]/"
# name: (category, source below <home>/frameworks). `require` is what ox_lib asks for; cfxlua-require provides it.
LIBRARIES = {
    "oxmysql": ("[ox]", "libs/oxmysql"),
    "ox_lib": ("[ox]", "libs/ox_lib"),
    "cfxlua-require": ("[ox]", "libs/cfxlua-require"),
    "ox_target": ("[ox]", "libs/ox_target"),
    "ox_inventory": ("[ox]", "libs/ox_inventory"),
    "mapmanager": ("[cfx]", CFX + "mapmanager"),
    "spawnmanager": ("[cfx]", CFX + "spawnmanager"),
    "baseevents": ("[cfx]", "libs/cfx/[system]/baseevents"),
}
ELSEWHERE = {
    "pma-voice": "https://github.com/AvarianKnight/pma-voice/releases",
    "illenium-appearance": "https://github.com/iLLeniumStudios/illenium-appearance/releases",
}
AFTER_THE_CORE = ("ox_inventory", "ox_target")
BRIDGE = {"es_extended": "esx", "qb-core": "qb", "qbx_core": "qbx", "ox_core": "ox", "ND_Core": "nd"}
OX_ACE = "".join(f"add_ace resource.ox_lib command.{c} allow\n" for c in ("add_ace", "remove_ace", "add_principal", "remove_principal"))


def bridges(found: list) -> dict[str, Path]:
    """{core: its bridge for ox_inventory}. A core made with `fivemforge new framework` brings one; it works only inside ox_inventory."""
    return {r.name: r.path / "ox_inventory" for r in found if (r.path / "ox_inventory" / "server.lua").is_file()}


def core_of(folder: Path) -> tuple[str, str] | None:
    """(framework, resource) of the server a folder lies in; the framework is `own` for a core made with `fivemforge new framework`."""
    server = startup.server_of(folder)
    found = find_resources(server / "resources") if server else []
    known = next(((frameworks.CORES[r.name], r.name) for r in found if r.name in frameworks.CORES), None)
    return known or next((("own", name) for name in bridges(found)), None)


def stale_bridge(found: list) -> dict[str, Path]:
    """{core: where its bridge belongs}, when the copy is missing or not the same: an update of ox_inventory or of the core does that."""
    bag = next((r.path for r in found if r.name == "ox_inventory"), None)
    out = {}
    for name, source in bridges(found).items() if bag else ():
        copy = bag / "modules" / "bridge" / name
        if any(not (copy / p.name).is_file() or (copy / p.name).read_bytes() != p.read_bytes() for p in source.glob("*.lua")):
            out[name] = copy
    return out


def _source(name: str) -> Path:
    return frameworks.root() / LIBRARIES[name][1]


def _provider(name: str) -> str | None:
    """The library that is called so, or that provides this name."""
    if name in LIBRARIES:
        return name
    for lib in LIBRARIES:
        found = find_resources(_source(lib)) if _source(lib).is_dir() else []
        if found and found[0].manifest_path and name in found[0].manifest.values("provide"):
            return lib
    return None


def add(server: Path, names: list[str], dry: bool = False) -> dict:
    if not frameworks.probe("libs")["ready"]:
        raise ForgeError("the libraries are not downloaded", next="fivemforge setup libs")
    if not names:
        raise ForgeError("which library?", ", ".join(LIBRARIES), next=f"fivemforge server add {quote(server)} oxmysql ox_lib")
    found = find_resources(server / "resources") if (server / "resources").is_dir() else []
    have = {n for r in found for n in (r.name, *(r.manifest.values("provide") if r.manifest_path else []))}
    new, there = [], [n for n in names if n in have]

    def need(name: str, asked: bool) -> None:
        if name in have or name in cfg.SYSTEM_RESOURCES:
            return
        lib = _provider(name)
        if not lib:
            page = ELSEWHERE.get(name)
            if asked or page:
                raise ForgeError(
                    f"{name} is not among the libraries of the forge",
                    f"download a release from {page} into {quote(server)}/resources/[standalone] and add `ensure " + name + "` to server.cfg"
                    if page
                    else "the forge has " + ", ".join(LIBRARIES),
                )
            missing.append(name)
            return
        if lib not in new:
            for d in startup.declared(find_resources(_source(lib))[0]):
                need(d, False)
            new.append(lib)

    missing: list[str] = []
    for n in names:
        need(n, True)
    config = cfg.parse(server)
    told = {x.args[0] for x in config.commands("ensure", "start") if x.args}
    first = [n for n in new if n not in AFTER_THE_CORE and n not in told and LIBRARIES[n][0] not in told]
    late = [n for n in new if n in AFTER_THE_CORE and n not in told and LIBRARIES[n][0] not in told]
    lines, notes = _settings(new, config, found)
    out = {"server": str(server), "added": {n: f"resources/{LIBRARIES[n][0]}/{n}" for n in new}, **({"already_there": there} if there else {}),
           "server_cfg": lines + [f"ensure {n}" for n in first + late]}
    own, bag = bridges(found), next((r.path for r in found if r.name == "ox_inventory"), None)
    place = {n: (bag or server / "resources/[ox]/ox_inventory") / "modules/bridge" / n for n in own} if "ox_inventory" in new else \
        stale_bridge(found) if "ox_inventory" in names else {}
    if place:
        out["bridge"] = {n: p.relative_to(server).as_posix() for n, p in place.items()}
    if missing:
        out["still_missing"] = missing
    if notes:
        out["notes"] = notes
    if dry:
        return {"dry_run": True, **out}
    for n in new:
        shutil.copytree(_source(n), server / "resources" / LIBRARIES[n][0] / n, ignore=IGNORE)
    for n, to in place.items():
        shutil.copytree(own[n], to, dirs_exist_ok=True)
    if new:
        _write(server, lines, first, late)
        own = settings(server)
        save_settings(server, third_party=sorted({*own.get("third_party", []), *(LIBRARIES[n][0] for n in new)}))
    return {**out, "next": [f"fivemforge check {quote(server)}", f"fivemforge boot {quote(server)}"]}


def _settings(new: list[str], config: cfg.Cfg, found: list) -> tuple[list[str], list[str]]:
    """Lines for server.cfg above the ensure lines, and what a person has to decide."""
    lines, notes = [], []
    rights = {" ".join(x.args[:2]) for x in config.commands("add_ace")}
    if "ox_lib" in new:
        lines += [x for x in OX_ACE.splitlines() if " ".join(x.split()[1:3]) not in rights]
        if not config.get("ox:locale"):
            lines.append('setr ox:locale "en"')
    if "ox_inventory" in new and not config.get("inventory:framework"):
        names = {r.name for r in found}
        core = next((BRIDGE[n] for n in BRIDGE if n in names), None) or next(iter(bridges(found)), None)
        if core:
            lines.append(f'setr inventory:framework "{core}"')
        else:
            notes.append("ox_inventory takes the ESX bridge unless `setr inventory:framework` names another one, and there is no framework here yet. "
                         "Make the core first: this command then finds it and puts its bridge in place")
    locked = [x for x in config.commands("add_convar_permission") if x.args[2:3] == ["mysql_connection_string"]]
    if "oxmysql" in new:
        if locked and not any(x.args[0] == "oxmysql" for x in locked):
            lines.append("add_convar_permission oxmysql read mysql_connection_string")
        if not config.value("mysql_connection_string"):
            notes.append("oxmysql needs a database: `fivemforge db start` runs one for this server and writes the connection string into secrets.cfg")
    return lines, notes


def _write(server: Path, lines: list[str], first: list[str], late: list[str]) -> None:
    """Settings and libraries go above the first start line; what works with a framework goes above the folder with the server's own resources."""
    path = server / "server.cfg"
    rows = read_text(path).splitlines()
    starts = [i for i, x in enumerate(rows) if re.match(r"\s*(?:ensure|start)\s", x)]
    at = starts[0] if starts else len(rows)
    own = next((i for i in starts if re.match(r"\s*ensure\s+\"?\[local\]", rows[i])), len(rows) if not starts else starts[-1] + 1)
    rows[own:own] = [f"ensure {n}" for n in late]
    rows[at:at] = [*lines, *(f"ensure {n}" for n in first)]
    write_text(path, "\n".join(rows) + "\n")

"""Server settings against cheaters: which ones a server.cfg lacks, and which scripts would stop working with them.

Reads the text of the client files without a syntax tree: `survey` asks this of every resource of a server."""
from __future__ import annotations

import re

from .lint import Report
from .resources import Resource
from .survey import KNOWN
from .util import clip

# native -> (length of the full argument list, place of isNetwork in it)
CREATES = {"CreateVehicle": (7, 5), "CreateObject": (7, 4), "CreateObjectNoOffset": (7, 4), "CreatePed": (8, 6), "CreatePedInsideVehicle": (6, 4)}
# function of a framework -> place of the same switch, which is on when left out
WRAPPERS = {"QBCore.Functions.SpawnVehicle": 3, "ESX.Game.SpawnVehicle": 4, "ESX.Game.SpawnObject": 3}
FOR_OTHERS = {*KNOWN["framework"], *KNOWN["library"], *KNOWN["target"]}  # a switch in these is the choice of whoever calls them
_MAKES = re.compile(r"(?<![\w.:])(" + "|".join(map(re.escape, (*CREATES, *WRAPPERS))) + r")\s*\(")
_SETS = re.compile(r"\.\s*state\s*:\s*set\s*\(")
_NOISE = re.compile(r"""--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'""", re.S)
OFF = {"", "0", "false", "inactive"}


def _arguments(code: str, at: int) -> list[str]:
    """The arguments of a call whose bracket opens before `at`."""
    out, depth, start = [], 0, at
    for m in re.compile(r"[(){}\[\],]|\b(?:function|end|then|do|repeat|until)\b").finditer(code, at):
        word = m[0]
        if word in ("(", "{", "[", "function", "then", "do", "repeat"):
            depth += 1
        elif word == "," and not depth:
            out.append(code[start:m.start()].strip())
            start = m.end()
        elif word != ",":
            depth -= 1
            if depth < 0:
                return [x for x in (*out, code[start:m.start()].strip()) if x]
    return out


def networked(name: str, args: list[str], for_others: bool = False) -> bool:
    """Whether a client call makes something every player sees. A vector for the place shortens the list; then the first true or
    false in it is the switch. A switch that is not written out counts as on, except in a library."""
    if name in WRAPPERS:
        at = WRAPPERS[name]
        return len(args) <= at or args[at] != "false"
    full, at = CREATES[name]
    if len(args) >= full:
        return args[at] == "true" or args[at] != "false" and not for_others
    return next((a == "true" for a in args if a in ("true", "false")), False)


def _creates(code: str, for_others: bool) -> int:
    for m in _MAKES.finditer(code):
        if not re.search(r"\bfunction\s+\Z", code[max(0, m.start() - 40) : m.start()]) and networked(m[1], _arguments(code, m.end()), for_others):
            return code.count("\n", 0, m.start()) + 1
    return 0


def _writes(code: str) -> int:
    """`LocalPlayer.state:set(key, value, true)` or the same for an entity: a state the client sends to everybody."""
    for m in _SETS.finditer(code):
        args = _arguments(code, m.end())
        if len(args) > 2 and args[2] == "true":
            return code.count("\n", 0, m.start()) + 1
    return 0


def in_the_way(report: Report, resources: list[Resource]) -> dict[str, dict[str, str]]:
    """{"creates": {resource: file:line}, "writes": {...}, "unread": {...}}: client code that lockdown and strict state bags stop,
    and the resources nobody can read because they are encrypted."""
    out: dict[str, dict[str, str]] = {"creates": {}, "writes": {}, "unread": {}}
    for r in resources:
        for f in report.lua(r):
            if "client" not in f.sides:
                continue
            if f.escrowed:
                out["unread"].setdefault(r.name, f.rel)
                continue
            if not _MAKES.search(f.text) and not _SETS.search(f.text):
                continue
            code = _NOISE.sub(lambda m: "''" + "\n" * m[0].count("\n") if m[0][:2] != "--" else "\n" * m[0].count("\n"), f.text)
            for kind, line in (("creates", _creates(code, r.name in FOR_OTHERS)), ("writes", _writes(code))):
                if line and r.name not in out[kind]:
                    out[kind][r.name] = f"{f.rel}:{line}"
    return out


def advise(convars: dict[str, str], report: Report, resources: list[Resource], limit: int = 8) -> dict:
    """What to add to this server.cfg now, and what to change in the scripts before the rest. Empty when nothing is missing."""
    have = {k.lower(): v.strip().lower() for k, v in convars.items()}
    blocks = in_the_way(report, resources)
    # qbx_core sets the main world itself, from its own convar.
    lock = "qbx:bucketlockdownmode" if any(r.name == "qbx_core" for r in resources) else "sv_entityLockdown"
    wanted = [
        ("sv_filterRequestControl", "set sv_filterRequestControl 2", "clients cannot take vehicles in which another player sits", None),
        ("sv_protectServerEntities", "setr sv_protectServerEntities true", "clients cannot delete what the server made; does nothing on Enhanced", None),
        (lock, f"set {lock} relaxed", "the server deletes vehicles, peds and props that client scripts create", ("creates", "create such things on the client: move them to the server, fivemforge recipe spawner")),
        ("sv_stateBagStrictMode", "setr sv_stateBagStrictMode true", "clients cannot write states others see", ("writes", "write such states on the client: write them on the server")),
    ]
    now, later = {}, {}
    for name, line, effect, stopped in wanted:
        if have.get(name.lower(), "") not in OFF:
            continue
        who = blocks[stopped[0]] if stopped else {}
        if who:
            later[line] = {"effect": effect, "first": f"{len(who)} resources {stopped[1]}", **clip([f"{k} ({v})" for k, v in who.items()], limit, "fivemforge survey <path> --full")}
        else:
            now[line] = effect
    unread = sorted(blocks["unread"]) if later or any(stopped and line in now for _, line, _, stopped in wanted) else []
    return {k: v for k, v in (
        ("add", now), ("later", later),
        ("unknown", {"note": "encrypted: ask the author, or try the setting on a test server", **clip(unread, limit)} if unread else None),
        ("guide", "fivemforge guide protection" if now or later else ""),
    ) if v}

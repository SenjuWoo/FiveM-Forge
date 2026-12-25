"""Commands and optional components register themselves here; cli.py and doctor only read the lists.

A new command is one decorated function in a module under commands/. Nothing else needs editing:

    from ..registry import command, arg

    @command("native", "Signature, side and docs of a native", "look up",
             args=[arg("name", nargs="+", help="name, part of a name, or 0xhash")],
             examples=["fivemforge native GetEntityCoords"])
    def native(a):
        return {...}                     # exit 0
        return {..., "ok": False}        # exit 1: findings
        raise ForgeError(msg, fix, next) # exit 2: bad input or a missing tool
"""
from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass, field
from typing import Callable

GROUPS = ["start", "look up", "code", "assets", "server", "ship", "forge"]


@dataclass
class Arg:
    names: tuple
    options: dict


@dataclass
class Command:
    name: str
    help: str
    fn: Callable
    group: str
    args: list = field(default_factory=list)
    examples: list = field(default_factory=list)
    notes: str = ""


@dataclass
class Component:
    """An optional download or build. probe() -> {"ready": bool, "version"?, "path"?, "fix"?}; fast and offline."""
    id: str
    unlocks: str
    probe: Callable
    install: Callable
    size: str = ""
    needs: list = field(default_factory=list)
    default: bool = False  # part of `fivemforge setup` without a name


COMMANDS: dict[str, Command] = {}
COMPONENTS: dict[str, Component] = {}
_loaded = False


def arg(*names, **options) -> Arg:
    return Arg(names, options)


def command(name: str, help: str, group: str, args=(), examples=(), notes: str = ""):
    if group not in GROUPS:
        raise ValueError(f"unknown command group {group!r}")

    def wrap(fn):
        if name in COMMANDS and COMMANDS[name].fn.__module__ != fn.__module__:
            raise ValueError(f"command {name!r} is defined twice")
        COMMANDS[name] = Command(name, help, fn, group, list(args), list(examples), notes)
        return fn
    return wrap


def component(id: str, unlocks: str, probe: Callable, size: str = "", needs=(), default: bool = False):
    def wrap(fn):
        COMPONENTS[id] = Component(id, unlocks, probe, fn, size, list(needs), default)
        return fn
    return wrap


def load() -> None:
    global _loaded
    if _loaded:
        return
    from . import commands
    for m in sorted(pkgutil.iter_modules(commands.__path__), key=lambda m: m.name):
        importlib.import_module(f"{commands.__name__}.{m.name}")
    _loaded = True

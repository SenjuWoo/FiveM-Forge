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

A command with several actions names them as the choices of its first argument. An option belongs to the actions its help begins with,
"build, mlo: keep the XML there", or to those of on="build mlo"; one that names none belongs to all. Help and errors of an action show
only what belongs to it, and an option of another action is refused.

`load("check")` imports the one module that holds the command, `load()` all of them.
"""
from __future__ import annotations

import importlib
import os
import re
import sys
from collections.abc import Callable
from functools import cached_property
from pathlib import Path

from .prepared import prepared

GROUPS = ["start", "look up", "code", "assets", "server", "ship", "forge"]
# Old command lines go on working under their new names; the answer names the new one. A name that ends with an option gives it the next word.
RENAMED = {
    **{f"server {x}": f"host {x}" for x in ("push", "sync", "connect", "connections", "disconnect", "mailbox")},
    "server deploy-plan": "host plan --server",
}
FOLDER = Path(__file__).resolve().parent / "commands"
TWIN = {"--out": "--in", "--in": "--out"}   # where something goes: both words work on every command


# Written out instead of @dataclass: every start of the forge makes these, and the module behind dataclass takes longer to load than plan.

class Arg:
    def __init__(self, names: tuple, options: dict, on: tuple = ()):
        self.names, self.options = names, options
        self.on = on        # the actions it belongs to; empty: those its help names

    @property
    def option(self) -> bool:
        return self.names[0].startswith("-")

    @property
    def dest(self) -> str:
        return self.options.get("dest") or self.names[0].lstrip("-").replace("-", "_")

    @property
    def flag(self) -> bool:
        return self.options.get("action") == "store_true"

    @property
    def repeats(self) -> bool:
        return self.options.get("action") == "append"

    @property
    def nargs(self):
        return 0 if self.flag else self.options.get("nargs") or 1

    @property
    def default(self):
        value = self.options.get("default", False if self.flag else None)
        if value is None and not self.option and self.nargs == "*":
            return []
        return list(value) if isinstance(value, list) else value

    @property
    def required(self) -> bool:
        return bool(self.options.get("required")) if self.option else self.nargs not in ("?", "*")

    @property
    def value(self) -> str:
        """The word that stands for the value in help: PATH, legacy|enhanced, X Y Z."""
        if self.flag:
            return ""
        if self.options.get("choices"):
            return "|".join(map(str, self.options["choices"]))
        word = self.options.get("metavar") or ({int: "N", float: "N"}.get(self.options.get("type"), "TEXT") if self.option else self.dest.upper())
        return " ".join(word) if isinstance(word, tuple) else word


# "build, mlo: ", "at (15), building/view (35): ", "mailbox push: ", "job, gang on QBCore: "
_LABEL = re.compile(r"[^:;()]*(?:\([^()]*\)[^:;()]*)*:\s")


def segments(text: str, actions) -> list[tuple[tuple, str]]:
    """Help text cut where it begins to speak of other actions: [(actions, text)], () for what holds for all of them."""
    out: list[tuple[tuple, str]] = []
    for part in re.split(r"(?<=;)\s+|(?<=\.)\s+(?=[a-z])", text or ""):
        m, items, named = _LABEL.match(part), [], []
        if m and len(m[0]) <= 70:
            items = [x.split(None, 1) for x in re.split(r",|/|\band\b|\bor\b", m[0].rstrip(": ")) if x.strip()]
            if items and items[0][0] in actions and all(len(x) == 1 or len(x[1]) < 30 for x in items):
                named = [x[0] for x in items if x[0] in actions]
        if named:
            # What stands behind the name of an action is a condition: "job on ESX: also a shared account" keeps it.
            extra = m[0].rstrip(": ") + ": " if any(len(x) > 1 for x in items) else ""
            out.append((tuple(named), extra + part[m.end():]))
        elif out:
            out[-1] = (out[-1][0], f"{out[-1][1]} {part}")
        elif part:
            out.append(((), part))
    return [(names, t.strip().rstrip(";").rstrip()) for names, t in out]


class Command:
    def __init__(self, name: str, help: str, fn: Callable, group: str, args: list[Arg], examples: list[str], notes: str = ""):
        self.name, self.help, self.fn, self.group, self.args, self.examples, self.notes = name, help, fn, group, args, examples, notes

    @cached_property
    def lead(self) -> Arg | None:
        """The argument that names the action; None when the command does one thing."""
        first = next((x for x in self.args if not x.option), None)
        return first if first and (first.options.get("choices") or first.dest == "action") else None

    @cached_property
    def actions(self) -> list[str]:
        if not self.lead:
            return []
        if self.lead.options.get("choices"):
            return list(self.lead.options["choices"])
        return [w for w in re.findall(r"[a-z][a-z0-9-]*", (self.lead.options.get("help") or "").split(";")[0]) if w not in ("or", "and")]

    @property
    def open(self) -> bool:
        """The first word may be something else than an action: `population DAVIS`."""
        return bool(self.lead) and not self.lead.options.get("choices")

    def belongs(self, x: Arg) -> tuple:
        """The actions an argument is for; () for all."""
        if x.on or not x.option:
            return x.on
        found = segments(x.options.get("help") or "", self.actions)
        return () if any(not names for names, _ in found) else tuple(dict.fromkeys(n for names, _ in found for n in names))

    def scoped(self, action: str | None) -> list[Arg]:
        """What a call of this action can take, without the word for the action itself."""
        return [x for x in self.args if x is not self.lead and (not action or not (on := self.belongs(x)) or action in on)]

    def about(self, x: Arg, action: str | None) -> str:
        """The help of an argument; for one action only the part that speaks of it."""
        text = x.options.get("help") or ""
        parts = [t for names, t in segments(text, self.actions) if action in names or not names] if action else []
        return "; ".join(parts) or text

    def does(self, action: str) -> str:
        """What an action does."""
        text = (self.lead.options.get("help") or "") if self.lead else ""
        return "; ".join(t for names, t in segments(text, self.actions) if action in names) or self.help


class Component:
    """An optional download or build. probe() -> {"ready": bool, "version"?, "path"?, "fix"?}; fast and offline."""

    def __init__(self, id: str, unlocks: str, probe: Callable, install: Callable, size: str, needs: list[str], default: bool, module: str):
        self.id, self.unlocks, self.probe, self.install, self.size, self.needs = id, unlocks, probe, install, size, needs
        self.default = default      # part of `fivemforge setup` without a name
        self.module = module        # of commands/, which registered it


COMMANDS: dict[str, Command] = {}
COMPONENTS: dict[str, Component] = {}
_loaded = False


def arg(*names, on: str = "", **options) -> Arg:
    return Arg(names, options, tuple(on.split()))


def command(name: str, help: str, group: str, args=(), examples=(), notes: str = ""):
    if group not in GROUPS:
        raise ValueError(f"unknown command group {group!r}")
    taken = {n for x in args for n in x.names}
    for x in args:
        if (twin := TWIN.get(x.names[0])) and twin not in taken:
            x.names = (*x.names, twin)

    def wrap(fn):
        if name in COMMANDS and COMMANDS[name].fn.__module__ != fn.__module__:
            raise ValueError(f"command {name!r} is defined twice")
        COMMANDS[name] = Command(name, help, fn, group, list(args), list(examples), notes)
        return fn
    return wrap


def component(id: str, unlocks: str, probe: Callable, size: str = "", needs=(), default: bool = False):
    module = sys._getframe(1).f_globals["__name__"]

    def wrap(fn):
        COMPONENTS[id] = Component(id, unlocks, probe, fn, size, list(needs), default, module)
        return fn
    return wrap


# ---- which module holds what --------------------------------------------------------------------------

def _modules() -> list[str]:
    return sorted(f[:-3] for f in os.listdir(FOLDER) if f.endswith(".py") and f != "__init__.py")


def _made() -> dict[str, dict]:
    load()
    return {c.name: {"module": c.fn.__module__.rpartition(".")[2], "group": c.group, "help": c.help, "actions": c.actions} for c in COMMANDS.values()}


def index() -> dict[str, dict]:
    """{command: {module, group, help, actions}}, made from the commands themselves whenever a file of commands/ changed: to know what
    there is, a start does not import forty modules."""
    return prepared("commands", [FOLDER, __file__], _made)


def renamed(words: list[str]) -> tuple[list[str], str]:
    """The call under its present name, and that name; "" when it is the present one."""
    if words[:1] == ["capabilities"]:
        rest, now = renamed(" ".join(words[1:]).split())
        return (["capabilities", *rest], now) if now else (words, "")
    new = RENAMED.get(" ".join(words[:2]), "")
    if not new:
        return words, ""
    head = new.split()
    if head[-1].startswith("--") and (len(words) < 3 or words[2].startswith("-")):
        head.pop()
    return [*head, *words[2:]], " ".join(head[:2])


def load(name: str | None = None) -> Command | None:
    """Import every module of commands/, or only the one that holds this command. Returns the command."""
    global _loaded
    if name and not _loaded and name not in COMMANDS and (row := index().get(name)):
        importlib.import_module(f"{__package__}.commands.{row['module']}")
    if not _loaded and (not name or name not in COMMANDS):
        for module in _modules():
            importlib.import_module(f"{__package__}.commands.{module}")
        _loaded = True
        for table, home in ((COMMANDS, lambda c: c.fn.__module__), (COMPONENTS, lambda c: c.module)):     # the same order whatever came first
            rows = sorted(table.items(), key=lambda kv: home(kv[1]))
            table.clear()
            table.update(rows)
    return COMMANDS.get(name) if name else None

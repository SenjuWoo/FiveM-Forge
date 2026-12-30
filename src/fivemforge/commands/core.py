"""capabilities, config: what the forge can do, and what it remembers of this PC."""
from __future__ import annotations

import difflib
import re

from .. import __version__
from ..calls import PROG, usage
from ..registry import COMMANDS, GROUPS, arg, command, index, load
from ..util import ForgeError, config, home, set_config, short

EXIT_CODES = {"0": "ok", "1": "findings", "2": "named failure or usage", "3": "forge bug", "130": "interrupted"}


def _row(x) -> dict:
    """An argument with everything a program needs to build the call."""
    kind = x.options.get("type")
    return {"name": x.names[0] if x.option else x.dest, **({"aliases": list(x.names[1:])} if x.names[1:] else {}), "nargs": x.nargs,
            **({"action": x.options["action"]} if x.flag or x.repeats else {}), "type": "bool" if x.flag else kind.__name__ if kind in (int, float) else "str",
            **({"choices": list(x.options["choices"])} if x.options.get("choices") else {}), **({"help": x.options["help"]} if x.options.get("help") else {}),
            **({"required": True} if x.required else {}), **({"default": x.default} if x.default not in (None, False, []) else {})}


def _shown(c, x, action: str | None) -> tuple[str, str]:
    """An argument for a reader: ("--limit N", "rows to print (20)")."""
    text = c.about(x, action)
    default = x.default
    if default not in (None, False, "", []) and str(default) not in text and not re.search(r"\bdefault\b", text):
        text = f"{text} (default {default})".strip()
    if x.repeats and "repeat" not in text:
        text = f"{text}; repeat it".lstrip("; ")
    return f"{x.names[0]} {x.value}".strip() if x.option else x.value, text


def _page(c, action: str = "") -> dict:
    """What one command, or one action of it, takes: only what belongs to it."""
    lead = f"{PROG} {c.name} {action}".strip()
    mine = c.scoped(action or None)
    examples = [x for x in c.examples if x == lead or x.startswith(lead + " ")] if action else c.examples
    return {"command": f"{c.name} {action}".strip(), **({"action": action} if action else {}), "help": c.does(action) if action else c.help,
            "usage": usage(c, action), "takes": dict(_shown(c, x, action) for x in mine if not x.option),
            "options": dict(_shown(c, x, action) for x in mine if x.option), "examples": examples, **({"notes": c.notes} if c.notes else {})}


def _actions(c) -> dict:
    """The actions of a command, each with a line of its own."""
    own = {a: short(re.split(r"[;:] |, for example", c.does(a), maxsplit=1)[0], 110) if c.does(a) != c.help else "" for a in c.actions}
    return {"command": c.name, "help": c.help, "actions": own if any(own.values()) else c.actions, "examples": c.examples[:6],
            **({"notes": c.notes} if c.notes else {}), "next": f"{PROG} capabilities {c.name} {c.actions[0]}"}


def _all_options(offset: int, limit: int | None) -> dict:
    """The whole catalogue for a program, in pages."""
    load()
    if offset < 0 or limit is not None and limit <= 0:
        raise ForgeError("--offset counts from 0 and --limit from 1", f"{PROG} capabilities --full --offset 0 --limit 10", next=f"{PROG} capabilities --full")
    rows = [{"command": c.name, "group": c.group, "help": c.help, **({"actions": c.actions} if c.actions else {}),
             "options": [{**_row(x), **({"on": list(on)} if (on := c.belongs(x)) else {})} for x in c.args]} for c in COMMANDS.values()]
    end = len(rows) if limit is None else offset + limit
    more = {"next_offset": end, "next": f"{PROG} capabilities --full --offset {end} --limit {limit}"} if end < len(rows) else {}
    return {"commands": rows[offset:end], "total": len(rows), "offset": offset, **more}


@command("capabilities", "Every command in one line; with a name its actions, with an action what it takes", "start",
         args=[
             arg("name", nargs="*", help="a command, then one of its actions"),
             arg("--full", action="store_true", help="every command with all options, for programs"),
             arg("--offset", type=int, metavar="N", help="with --full: skip N commands"),
             arg("--limit", type=int, metavar="N", help="with --full: show at most N commands"),
         ],
         examples=["fivemforge capabilities", "fivemforge capabilities check", "fivemforge capabilities live place",
                   "fivemforge capabilities host mailbox push"])
def capabilities(a) -> dict:
    head = {"forge": "FiveM-Forge", "version": __version__}
    words = " ".join(a.name).split()
    if not words:
        if a.full:
            return {**head, **_all_options(a.offset or 0, a.limit)}
        if a.offset is not None or a.limit is not None:
            raise ForgeError("--offset and --limit belong to --full", f"{PROG} capabilities --full", next=f"{PROG} capabilities --full")
        rows = index()
        groups = {g: {n: r["help"] for n, r in rows.items() if r["group"] == g} for g in GROUPS}
        return {**head, "commands": {g: v for g, v in groups.items() if v}, "exit_codes": EXIT_CODES, "next": f"{PROG} capabilities <command>"}
    c = load(words[0])
    if not c:
        low = words[0].lower()
        close = difflib.get_close_matches(low, list(index()), 1, 0.75)
        owners = [n for n, row in index().items() if low in row["actions"]]
        back = " ".join([PROG, "capabilities", *([owners[0], low] if owners else [*close, *words[1:2]])]) if close or owners else f"{PROG} plan {low}"
        raise ForgeError(f"no command {words[0]!r}", back if close or owners else f"what can be made with it: {back}", next=back)
    back = f"{PROG} capabilities {c.name}"
    if a.full or a.offset is not None or a.limit is not None:
        raise ForgeError("--full, --offset and --limit are for the list of all commands", back, next=back)
    if words[:2] == ["host", "mailbox"]:
        from ..server.mailops import describe
        got = describe(" ".join(words[2:]), [_row(x) for x in c.args])
        by_name = {x.names[0]: x for x in c.args}
        return {**head, **got, "options": dict(_shown(c, by_name[row["name"]], "mailbox") for row in got["options"])}
    if len(words) > 2:
        raise ForgeError(f"a command and one action, not {' '.join(words)!r}", back, next=back)
    if len(words) == 1:
        return {**head, **(_actions(c) if c.actions and len(c.args) > 8 else _page(c))}
    if words[1] not in c.actions:
        close = difflib.get_close_matches(words[1].lower(), c.actions, 1, 0.6)
        if words[1] in index():
            raise ForgeError(f"{words[1]} is a command of its own, not an action of {c.name}", f"{PROG} capabilities {words[1]}", next=f"{PROG} capabilities {words[1]}")
        raise ForgeError(f"{c.name} has no action {words[1]!r}" + (f": choose from {', '.join(c.actions)}" if c.actions else ", it does one thing"),
                         f"{back} {close[0]}" if close else back, next=f"{back} {close[0]}" if close else back)
    return {**head, **_page(c, words[1])}


def public_config() -> dict:
    """The config without secrets."""
    return {k: ("set" if any(w in k.lower() for w in ("key", "password", "token")) else v) for k, v in config().items()}


@command("config", "Show or change personal settings (kept out of the repo)", "forge",
         args=[arg("pair", nargs="*", help="key=value to set, key= to remove")],
         examples=["fivemforge config", "fivemforge config tools.blender=C:/Blender/blender.exe"],
         notes="Known keys: server (default server folder), gta (GTA V folder), author, tools.<name>, offline=true (no downloads: commands stop and name the address). "
               "A server licence key is never stored here; it goes into that server's own secrets.cfg.")
def config_cmd(a) -> dict:
    for p in a.pair:
        k, sep, v = p.partition("=")
        if not sep:
            raise ForgeError(f"expected key=value, got {p!r}", "fivemforge config author=Name")
        if "licen" in k.lower():
            raise ForgeError("the licence key belongs in the server folder, not here",
                             "put `sv_licenseKey <key>` in that server's secrets.cfg")
        if k.startswith("tools."):
            tools = dict(config().get("tools") or {})
            tools[k[6:]] = v
            set_config(tools={t: x for t, x in tools.items() if x} or None)
        else:
            set_config(**{k: v or None})
    return {"path": str(home() / "config.json"), "config": public_config()}

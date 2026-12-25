"""Server folders and running servers: artifacts, server.cfg, creation, manifest scan, processes, logs, database, live link.

A server folder holds server.cfg and resources/. The forge keeps two things in it:
  .fivemforge.json  {"server": {"edition", "build", "framework"}}, meant to be committed
  .fivemforge/      process state, log, database files and tokens, git-ignored
"""
from __future__ import annotations

from pathlib import Path

from ..util import ForgeError, config, load_json, save_json

EDITIONS = ("legacy", "enhanced")


def is_server(p: Path) -> bool:
    return (p / "server.cfg").is_file()


def locate_server(target: str | None) -> Path:
    """The folder named on the command line, else the current folder or a parent with a server.cfg, else the one started last."""
    if target:
        p = Path(target).resolve()
        if p.is_file() and p.suffix == ".cfg":
            p = p.parent
        if not p.is_dir():
            raise ForgeError(f"no such folder: {target}", "give the folder that holds server.cfg", next="fivemforge server create <folder>")
        if not is_server(p):
            raise ForgeError(
                f"no server.cfg in {p}", "give the folder that holds server.cfg and resources/", next="fivemforge server create <folder>"
            )
        return p
    here = Path.cwd().resolve()
    for d in (here, *here.parents):
        if is_server(d):
            return d
    last = config().get("server")
    if last and is_server(Path(last)):
        return Path(last)
    raise ForgeError(
        "no server folder here",
        "run this inside the folder that holds server.cfg, or pass --server <folder>",
        next="fivemforge server create <folder>",
    )


def settings(server: Path) -> dict:
    """The `server` part of .fivemforge.json."""
    p = server / ".fivemforge.json"
    try:
        own = load_json(p).get("server") if p.is_file() else {}
    except (ValueError, OSError, AttributeError) as e:
        raise ForgeError(f"{p} is not readable: {e}", 'expected {"server": {"edition": "legacy"}}') from e
    own = own if isinstance(own, dict) else {}
    if own.get("edition", "legacy") not in EDITIONS:
        raise ForgeError(f"{p}: unknown edition {own['edition']!r}", "legacy or enhanced")
    return {"edition": "legacy", **own}


def save_settings(server: Path, **values) -> None:
    p = server / ".fivemforge.json"
    whole = load_json(p) if p.is_file() else {}
    whole["server"] = {k: v for k, v in {**(whole.get("server") or {}), **values}.items() if v is not None}
    save_json(p, whole, indent=2)


def state_dir(server: Path) -> Path:
    d = server / ".fivemforge"
    d.mkdir(exist_ok=True)
    if not (d / ".gitignore").is_file():
        (d / ".gitignore").write_text("*\n", encoding="utf-8")
    return d


def load_state(server: Path, name: str) -> dict:
    try:
        return load_json(server / ".fivemforge" / f"{name}.json")
    except (OSError, ValueError):
        return {}


def quote(path) -> str:
    """A path as an argument in a command that is printed."""
    text = Path(path).as_posix()
    return f'"{text}"' if " " in text else text

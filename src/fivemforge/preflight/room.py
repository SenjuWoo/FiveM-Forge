"""The test server on this PC: as small as the change allows, apart from everything live, and the same one every time.

It is a `server devcopy` that holds only what the changed resources need, with forge-live and the helper resource forge-preflight in it. The
helper lies in the test server alone, so no upload can take it along.
"""
from __future__ import annotations

import re
import secrets
import socket
import time
from pathlib import Path

from .. import content
from ..resources import Resource, find_resources
from ..server import cfg, database, devcopy, game, live, logs, process, quote, startup
from ..util import PKG, ForgeError, home, read_text, write_text
from . import notes

HELPER = PKG / "live" / "forge-preflight"
NAME = HELPER.name
SLOTS = 10
FROM_ALL = "# the key of all test servers on this PC; a key of its own goes here without this line"
USES = re.compile(r"exports(?:\.([A-Za-z_]\w*)\s*[:.]|\[\s*['\"]([\w-]+)['\"]\s*\])|['\"]@([\w-]+)/")
LOCAL_ONLY = (
    "many players at once",
    "clashes with resources that are not on the test server",
    "encrypted resources: they were left out",
    "the real data in the live database",
    "a server on Linux, where big and small letters in file names count",
)


def folder(project: Path, into: str | None) -> Path:
    """The test server of this project: the one that was named, the one of last time, or one beside the project."""
    kept = notes.read(project).get("server")
    return Path(into or kept or project.with_name(f"{project.name}-test")).resolve()


def closure(wanted: list[Resource], known: dict[str, Resource]) -> list[str]:
    """The resources a test needs: those themselves, what they declare, and what their code calls by name."""
    provides = {p: r.name for r in known.values() if r.manifest_path for p in r.manifest.values("provide")}
    out, todo = [], [r.name for r in wanted]
    while todo:
        name = todo.pop(0)
        res = known.get(name) or known.get(provides.get(name, ""))
        if res is None or res.name in out:
            continue
        out.append(res.name)
        if res.manifest_path:
            todo += startup.declared(res)
            todo += [n for pair in USES.findall(read_text(res.manifest_path) + cfg.script_text(res)) for n in pair if n]
    return out


def apart(server: Path) -> list[str]:
    """What ties this server to the world outside, by the name of the setting and never with its value."""
    parsed, out = cfg.parse(server), []
    if cfg.is_public(parsed):
        out.append("endpoint_add_tcp, endpoint_add_udp: it listens on more than 127.0.0.1")
    if cfg.slots(parsed) > SLOTS:
        out.append(f"sv_maxClients: {cfg.slots(parsed)} slots, a test server has at most {SLOTS}")
    listed = parsed.get("sv_master1")
    if not (listed and listed.convar) or listed.convar[1].strip():
        out.append('sv_master1: it puts itself into the public list; "" keeps it out')
    who = database.login(server)
    if who and who["host"].lower() not in database.LOOPBACK:
        out.append("mysql_connection_string: the database is not on this PC")
    out += [f"{name}: a login for something that is not on this PC" for name in dict.fromkeys(x.convar[0] for x in parsed.lines if x.convar and devcopy.login_away(x.convar[1]))
            if name.lower() != "mysql_connection_string"]
    return out


def need_apart(server: Path) -> None:
    if why := apart(server):
        raise ForgeError(f"this is no server for a test, and it was not started: {'; '.join(why)}",
                         f"change that in the .cfg files of {server}, or let the forge make a server of its own with --into <new folder>",
                         next=f"fivemforge server scan {quote(server)}")


def free_port(first: int = 30120) -> int:
    for port in range(first, first + 60):
        try:
            for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
                with socket.socket(socket.AF_INET, kind) as s:
                    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    s.bind(("127.0.0.1", port))
            return port
        except OSError:
            continue
    raise ForgeError(f"no free port between {first} and {first + 59}", "end a server that runs on this PC, or name a port with --port")


def make(project: Path, server: Path, names: list[str], wanted: list[str], port: int, ask: dict) -> dict:
    """Make the server or renew it, with these resources as they are in the project now. `wanted` start also when the server.cfg does not name them yet."""
    fresh = not server.exists() or not any(server.iterdir())
    if not fresh:
        if not (server / devcopy.MADE).is_file():
            raise ForgeError(f"{server} was not made by the forge, so nothing is written there", "--into <new folder> takes another place",
                             next="fivemforge preflight start --into <new folder>")
        need_apart(server)
    (server / "resources" / NAME / "list.lua").unlink(missing_ok=True)     # written anew each time, so no change of somebody to put aside
    made = devcopy.devcopy(project, server, port=port, force=not fresh, only=set(names), add=(HELPER,), start=tuple(wanted))
    token = secrets.token_hex(4)
    write_text(server / "resources" / NAME / "list.lua", "-- Written by `fivemforge preflight start`.\nPreflight = " + content.lua({"run": token, **ask}) + "\n")
    if fresh:       # `db start` writes the login of the database it makes, and only into an empty setting
        login = server / "secrets.cfg"
        write_text(login, re.sub(r'(?m)^(set mysql_connection_string) ".*"$', r'\1 ""', read_text(login)), private=True)
    need_apart(server)
    notes.remember(project, server=str(server), run=token)
    return made


def same(wanted: list[Resource], server: Path) -> list[str]:
    """Resources whose copy is not byte for byte what the project holds."""
    there = {r.name: r for r in find_resources(server / "resources")}
    return [r.name for r in wanted if r.name not in there or notes.mark(there[r.name]) != notes.mark(r)]


def port_of(server: Path) -> int:
    return cfg.endpoints(cfg.parse(server))["tcp"][0][1]


def join_line(server: Path) -> str:
    return f"join: open the link under open_for_them, or in FiveM press F8 and type: connect 127.0.0.1:{port_of(server)}"


def join_link(server: Path) -> str:
    return f"fivem://connect/127.0.0.1:{port_of(server)}"


def key_file() -> Path:
    """Where a person writes the key once for every test server of this PC."""
    return home() / "test-server-key.cfg"


def _pasted(file: Path) -> str:
    """The key in this file, however somebody pasted it: in its line, or alone when it looks like one or nothing else stands there. Anything else may be another secret."""
    raw = file.read_bytes()
    text = raw.decode("utf-16", "replace") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else read_text(file)
    lines = [re.sub(r"(?:#|//).*", "", x).strip() for x in text.splitlines()]
    named = [k for x in lines if (m := re.match(r"(?i)(?:set\s+)?sv_licenseKey\b(.*)", x)) for k in re.findall(r"\w{20,}", m[1])]
    alone = [m[1] for x in lines if (m := re.fullmatch(r"""["']?(\w{20,})["']?""", x)) and (m[1].startswith("cfxk_") or len([*filter(None, lines)]) == 1)]
    return next(iter([*reversed(named), *reversed(alone)]), "")


def has_key(server: Path) -> bool:
    """Has this test server a licence key, its own or the one for all? The key goes from file to file and nowhere else."""
    kept, login = key_file(), server / "secrets.cfg"
    own, text = cfg.licence(cfg.parse(server))["state"] == "set", read_text(login) if login.is_file() else ""
    if own and FROM_ALL not in text:
        return True
    if not kept.is_file():
        write_text(kept, f"# The licence key for the test servers on this PC. Make a free one at {process.KEY_PAGE}\n"
                         "# and paste it between the quotes, then save. Not the key of a live server. Never send this file to anyone.\n"
                         'sv_licenseKey ""\n', private=True)
    key = _pasted(kept)
    if not key:
        return own
    text = re.sub(rf"(?im)^\s*(?:set\s+)?sv_licenseKey\b.*\n?|^{re.escape(FROM_ALL)}\n?", "", text)
    write_text(login, f'{text.rstrip()}\n{FROM_ALL}\nset sv_licenseKey "{key}"\n', private=True)
    return True


def need_database(server: Path, names: list[str]) -> dict:
    """Start the database on this PC when something in the server asks for one."""
    if "oxmysql" not in names:
        return {}
    got = database.start(server)
    return {"database": f"on this PC, port {got['port']}", **({"tables": f"fivemforge db import {quote(server)} <file.sql>, for the tables it needs"} if not got.get("already") else {})}


def up(server: Path, changed: list[str], wait: float) -> dict:
    """Start it, or load the changed resources again when it runs. {"ready", "started": [names], "problems", "lines"}"""
    running = process.state(server)["running"]
    if running:
        lines = []
        for line in ("refresh", *(f"ensure {devcopy.quoted(n)}" for n in (*changed, NAME))):
            lines += process.run(server, line, 1.5)["output"]
        got = process.status(server)
    else:
        got = process.start(server, wait)
        lines = process.read_log(server)
    return {"ready": got.get("phase") == "ready", "started": started(changed, lines), "phase": got.get("phase"), "reason": got.get("reason"), "fix": got.get("fix"),
            "problems": logs.problems(lines, 12)}


def started(names: list[str], lines: list[str]) -> list[str]:
    return [n for n in names if any(re.search(rf"Started resource {re.escape(n)}(?![\w-])", logs.strip(x)) for x in lines)]


def needs_new_start(wanted: list[str], names: list[str], known: dict[str, Resource], before: dict) -> bool:
    """Is loading the wanted resources again not enough? Not when the server holds others than last time, when one they only need has changed,
    or when one that stays depends on them and would end with them."""
    marks = before.get("loaded_as") or {}
    stay = [known[n] for n in names if n not in wanted]
    return set(marks) != set(names) or any(marks[r.name] != notes.mark(r) or set(startup.declared(r)) & set(wanted) for r in stay)


def log_so_far(server: Path) -> dict:
    """Where the log of a running server stands, so that `log_of` leaves out what an earlier test wrote. {} when it does not run: a start begins a new log."""
    now = process.state(server)
    return {"since": now.get("since"), "lines": len(process.read_log(server))} if now["running"] else {}


def log_of(server: Path, kept: dict) -> list[str]:
    """What the server wrote since this test began; nothing when it never ran for it."""
    since, before = process.state(server).get("since") or 0, kept.get("log") or {}
    if before and since == before.get("since"):
        lines = process.read_log(server)
        return lines[before["lines"]:] if len(lines) >= before["lines"] else lines
    return process.read_log(server) if since >= kept.get("began", 0) else []


def about(problems: dict, names: list[str]) -> list[dict]:
    """The errors that belong to these resources, or to none in particular."""
    return [p for p in problems.get("items", []) if p["level"] == "error" and logs.whose(p) in ("", *names)]


def stop(project: Path, with_game: bool = False) -> dict:
    """Only the server that `preflight start` made for this project."""
    kept = notes.read(project).get("server")
    if not kept or not (Path(kept) / devcopy.MADE).is_file():
        return {"ok": True, "note": "no test server of this project is known"}
    server = Path(kept)
    closed = {}
    if with_game and process.state(server)["running"]:
        try:
            closed = {"game": game.close(server)}
        except ForgeError as e:      # the server ends all the same
            closed = {"game": {"ok": False, "error": str(e), "fix": e.fix}}
    out: dict = process.stop(server) if process.state(server)["running"] else {"note": "it was not running"}
    if (server / "mariadb").is_dir():
        out["database"] = database.stop(server)
    return {"ok": True, "server": kept, **closed, **out}


def client_log(since: float) -> Path | None:
    """The newest log of a game on this PC that was written after the test began; the game may be closed by now."""
    return live.client_log(max(900.0, time.time() - since))

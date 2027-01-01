"""server.cfg read the way the server reads it, and what is wrong in it.

Facts from the console source: `;` and line ends separate commands, quotes protect both, `exec` inserts another file where it
stands, convar names ignore case, and a comment does not protect a `;`: in `# note; ensure x` the second half runs.
"""
from __future__ import annotations

import difflib
import functools
import glob
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .. import leaks
from ..leaks import mask  # noqa: F401 (part of this module's interface)
from ..resources import Resource, find_resources
from ..util import KNOWLEDGE, load_json, read_text, run_proc, which

SETTERS = {"set", "setr", "sets", "seta"}
SYSTEM_RESOURCES = {"chat", "monitor", "txadmin", "webpack", "yarn"}  # inside the server itself
SECRET = leaks.ANY


@functools.lru_cache(1)
def facts() -> dict:
    d = load_json(KNOWLEDGE / "data" / "server_cfg.json")
    d["by_lower"] = {k.lower(): k for k in d["convars"]}
    d["commands_lower"] = {k.lower(): v for k, v in d["commands"].items()}
    return d


@dataclass
class Line:
    file: str   # relative to the server folder
    line: int
    name: str
    args: list[str]

    @property
    def convar(self) -> tuple[str, str] | None:
        """(name, value) when this line sets a convar, with or without `set`."""
        if self.name in SETTERS:
            return (self.args[0], self.args[1]) if len(self.args) >= 2 else None
        if self.args and self.name.lower() not in facts()["commands_lower"]:
            return self.name, self.args[0]
        return None


@dataclass
class Cfg:
    server: Path
    lines: list[Line] = field(default_factory=list)      # in the order the server runs them
    files: list[str] = field(default_factory=list)
    missing: list[tuple[Line, str]] = field(default_factory=list)
    leaks: list[Line] = field(default_factory=list)      # commands hidden in comments

    def get(self, name: str) -> Line | None:
        """The last line that sets this convar."""
        return next((x for x in reversed(self.lines) if x.convar and x.convar[0].lower() == name.lower()), None)

    def value(self, name: str, default: str = "") -> str:
        x = self.get(name)
        return x.convar[1] if x else default

    def commands(self, *names: str) -> list[Line]:
        return [x for x in self.lines if x.name.lower() in names]  # the console ignores case


def _json_end(text: str, i: int) -> int:
    """Where the JSON value that starts at text[i] ends, or i. A bare list or object is one argument, over lines too."""
    try:
        return json.JSONDecoder().raw_decode(text, i)[1]
    except ValueError:
        return i


def commands(text: str):
    """(line number, command text, hidden) as the server cuts its buffer; hidden: it stands behind a comment on the same line."""
    i, line, start, quoted, comment = 0, 1, 0, False, False
    at = 1
    while i <= len(text):
        ch = text[i] if i < len(text) else "\n"
        if not quoted and ch in "[{":
            end = _json_end(text, i)
            if end > i:
                line += text.count("\n", i, end)
                i = end
                continue
        if ch == '"':
            quoted = not quoted
        if ch == "\n" or (ch == ";" and not quoted):
            part = text[start:i]
            yield at, part, comment
            comment = ch == ";" and (comment or bool(re.search(r"(^|\s)(#|//)", re.sub(r'"[^"]*"', "", part))))
            quoted, start = False, i + 1
            line += ch == "\n"
            at = line
        i += 1


def tokenize(text: str) -> list[str]:
    out, i, n = [], 0, len(text)
    while True:
        while i < n and text[i] <= " ":
            i += 1
        if i >= n or text[i] == "#" or text.startswith("//", i):
            return out
        end = _json_end(text, i) if text[i] in "[{" else i
        if end > i:
            out.append(text[i:end])
            i = end
        elif text[i] == '"':
            j, buf = i + 1, ""
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    j += 1
                buf += text[j]
                j += 1
            out.append(buf)
            i = j + 1
        else:
            j = i
            while j < n and text[j] > " ":
                j += 1
            out.append(text[i:j])
            i = j


def parse(server: Path, start: str = "server.cfg", resources: dict[str, Resource] | None = None) -> Cfg:
    """Every command from start and the files it executes, in the order they run."""
    cfg = Cfg(server)

    def run(name: str, chain: tuple, by: Line | None):
        path = server / name
        if name.startswith("@"):
            res, _, inner = name[1:].partition("/")
            path = resources[res].path / inner if resources and res in resources else server / "?"
        if not path.is_file():
            if by:
                cfg.missing.append((by, name))
            return
        if name not in cfg.files:
            cfg.files.append(name)
        for no, text, hidden in commands(read_text(path)):
            args = tokenize(text)
            if not args:
                continue
            x = Line(name, no, w if (w := args[0].lower()) in SETTERS else args[0], args[1:])  # the console ignores case
            cfg.lines.append(x)
            if hidden:
                cfg.leaks.append(x)
            if x.name.lower() == "exec" and x.args and x.args[0] not in chain:
                run(x.args[0], (*chain, x.args[0]), x)

    run(start, (start,), None)
    return cfg


def game_build(value: str) -> int | None:
    """The number behind sv_enforceGameBuild, which also takes names such as mp2024_02."""
    names = {a: int(b) for b, row in facts()["builds"]["legacy"].items() for n in row.split() for a in (n, n if n.startswith("mp") else "mp" + n)}
    value = value.strip().lower()
    return int(value) if value.isdigit() else names.get(value)


def licence(cfg: Cfg) -> dict:
    """{"state": set | empty | missing, "file", "line"}; the value itself never leaves this function."""
    x = cfg.get("sv_licenseKey")
    if not x:
        return {"state": "missing"}
    value = x.convar[1].strip()
    real = value and not re.fullmatch(r"(?i)changeme|none|<.*>|cfxk_\.*|your.*", value)
    return {"state": "set" if real else "empty", "file": x.file, "line": x.line}


def endpoints(cfg: Cfg) -> dict:
    """{"tcp": [(host, port)], "udp": [...]}; without any endpoint the server listens on 0.0.0.0:30120."""
    out = {}
    for kind in ("tcp", "udp"):
        rows = []
        for x in cfg.commands(f"endpoint_add_{kind}"):
            m = re.fullmatch(r"\[?(.*?)\]?:(\d+)", x.args[0]) if x.args else None
            if m:
                rows.append((m[1], int(m[2])))
        out[kind] = rows or [("0.0.0.0", 30120)]
    return out


def is_local(address: str) -> bool:
    return re.sub(r"(?<=[\]\w]):\d+$", "", address).strip("[]") in ("127.0.0.1", "::1", "localhost")


def is_public(cfg: Cfg) -> bool:
    return any(not is_local(f"[{h}]") for rows in endpoints(cfg).values() for h, _ in rows)


def slots(cfg: Cfg) -> int:
    v = cfg.value("sv_maxClients", "30")
    return int(v) if v.isdigit() else 30


# ---- findings --------------------------------------------------------------------------------------------------------------

# rule id -> (level, summary, why)
RULES = {
    "CFG-SECRET": (
        "error",
        "a secret can reach Git",
        "bots collect keys from public repositories within minutes; Cfx revokes licence keys it finds there",
    ),
    "CFG-SECRET-PUBLIC": ("error", "a secret is sent to every client", "setr copies the value to every player and sets publishes it in /info.json"),
    "CFG-STALE": ("warning", "this setting has no effect any more", "old guides still list it; the server ignores it"),
    "CFG-EDITION": ("warning", "this setting does not exist on the chosen edition", "Legacy and Enhanced servers have different consoles"),
    "CFG-UNKNOWN": (
        "warning",
        "neither the server nor a resource knows this name",
        "a misspelled line is ignored without an error on Legacy, so the server runs with the default",
    ),
    "CFG-VALUE": ("error", "the value is outside what the server accepts", ""),
    "CFG-ORDER": (
        "error",
        "set after the resource that reads it was started",
        "server.cfg runs from top to bottom; a resource reads its convars when it starts",
    ),
    "CFG-RESOURCE": ("error", "ensure names a resource that is not there", "the server prints one yellow line and goes on without it"),
    "CFG-DEPENDENCY": ("error", "a resource needs one that is not on the server",
                       "the server prints `Could not find dependency` and does not start it, nor what depends on it"),
    "CFG-BRIDGE": ("error", "ox_inventory does not know the framework",
                   "it loads modules/bridge/<inventory:framework>, esx without that setting. With the wrong one no player gets an inventory. "
                   "An update of ox_inventory removes a folder that was put in there"),
    "CFG-STRICT": ("warning", "strict state bags switch off a part of a resource",
                   "with setr sv_stateBagStrictMode true a client cannot write states: LocalPlayer.state:set(key, value, true) changes nothing any more, "
                   "neither on that client nor for others, so what reads the key keeps the value the server set last"),
    "CFG-CHAT": (
        "warning",
        "a resource folder named chat is skipped",
        "the chat ships with the server since 2026; resources_useSystemChat false brings the folder back",
    ),
    "CFG-DUPLICATE": ("error", "two folders hold a resource with the same name", "the server uses one of them and skips the other"),
    "CFG-FILE": ("warning", "exec names a file that is not there", "the server prints `No such config file` and goes on without its settings"),
    "CFG-COMMENT": ("warning", "a command inside a comment runs", "the server splits a line at every ; before it looks for comments"),
    "CFG-BUILD": ("error", "the game build does not exist for this edition", "clients cannot join with a build that is not offered"),
    "CFG-POOL": ("error", "a pool increase that clients refuse", "clients check the request against the official limits and stop connecting"),
    "CFG-OPEN": ("warning", "an open door on a public server", ""),
    "CFG-GRANT": (
        "error",
        "a resource may not read a setting it needs",
        "after the first add_convar_permission for a convar every resource without its own line gets the default, without an error",
    ),
    "CFG-ENDPOINT": ("warning", "endpoints that do not match", "the game needs TCP and UDP on the same port; Enhanced takes one of each"),
    "CFG-DEV": ("error", "a development resource on a server others can reach", "it runs any code it is given"),
}


def _committed(server: Path, rel: str) -> bool | None:
    """True: Git would take this file. False: ignored. None: no repository here."""
    if not any((d / ".git").exists() for d in (server, *server.parents)):
        return None
    git = which("git")
    if not git:
        return None
    return run_proc([git, "-C", server, "check-ignore", "-q", rel], timeout=30)["code"] != 0


CLIENT_STATE = re.compile(r"""LocalPlayer\.state:set\(\s*['"]?([\w:.]+)['"]?\s*,(?:(?!:set\().){0,300}?,\s*true\s*\)""", re.S)


def script_text(res: Resource) -> str:
    """Script text of a resource, for finding the convars it reads."""
    out = []
    for f in res.files:
        p = res.path / f
        if f.endswith((".lua", ".js")) and not re.search(r"(^|/)(web|html|ui|tests?)/", f) and p.stat().st_size < 3_000_000:
            out.append(read_text(p))
    return "\n".join(out)


def is_secret(name: str, value: str) -> bool:
    known = facts()["convars"].get(facts()["by_lower"].get(name.lower(), ""))
    return bool(value) and (bool(known and known.get("secret")) or name.lower() == "sv_licensekey" or bool(SECRET.search(value))
                            or bool(re.search(r"(?i)(passw(or)?d|[_:.-](pass|salt)|pwd|secret|token|api_?key|webhook)$", name))
                            or len(value) > 11 and " " not in value and bool(re.search(r"(?i)[_:.-]key$", name)))


def check(server: Path, edition: str, resources: list[Resource] | None = None) -> list[dict]:
    """Findings for server.cfg and the files it executes: {rule, level, file, line, message, fix?}."""
    data, out = facts(), []
    found = resources if resources is not None else (find_resources(server / "resources") if (server / "resources").is_dir() else [])
    by = {r.name: r for r in found}
    cfg = parse(server, resources=by)
    public = is_public(cfg)

    def add(rule: str, x: Line | None, message: str, fix: str = "", level: str = ""):
        out.append(
            {
                "rule": rule,
                "level": level or RULES[rule][0],
                "file": x.file if x else "server.cfg",
                "line": x.line if x else 0,
                "message": message,
                **({"fix": fix} if fix else {}),
            }
        )

    texts: dict[str, str] = {}

    def text_of(name: str) -> str:
        if name not in texts:
            texts[name] = script_text(by[name])
        return texts[name]

    # what is started, in order: resource name -> position in cfg.lines
    started: dict[str, int] = {}
    for i, x in enumerate(cfg.lines):
        if x.name in ("ensure", "start") and x.args:
            name = x.args[0]
            if re.fullmatch(r"\[.*\]", name):
                members = [r.name for r in found if name in r.path.relative_to(server / "resources").parts] if (server / "resources").is_dir() else []
                if not members and not any((server / "resources").rglob(glob.escape(name))):
                    add("CFG-RESOURCE", x, f"no resource below a folder named {name}", "remove the line or fix the folder name")
                for m in members:
                    started.setdefault(m, i)
            elif name in by:
                started.setdefault(name, i)
            elif name not in SYSTEM_RESOURCES and not any(name in r.manifest.values("provide") for r in found if r.manifest_path):
                close = difflib.get_close_matches(name, by, 1, 0.7)
                add(
                    "CFG-RESOURCE",
                    x,
                    f"there is no resource named {name}",
                    f"did you mean {close[0]}?" if close else "add the resource or remove the line",
                )

    # every convar with its last position
    for i, x in enumerate(cfg.lines):
        cv = x.convar
        if x.name in SETTERS and not cv:
            add("CFG-VALUE", x, f"`{x.name}` needs a name and a value", 'write set name "value"')
            continue
        if not cv:
            only = data["commands_lower"].get(x.name.lower())
            if only and only != edition:
                add("CFG-EDITION", x, f"the {edition} server has no command {x.name}", "remove it")
            elif only is None and not x.args and x.name.lower() not in data["by_lower"]:
                add("CFG-UNKNOWN", x, f"{x.name} is not a server command", "remove it", level="info")
            continue
        name, value = cv
        known = data["convars"].get(data["by_lower"].get(name.lower(), ""))
        secret = is_secret(name, value)
        if secret and x.name in ("setr", "sets"):
            add("CFG-SECRET-PUBLIC", x, f"{x.name} {name} sends a secret to every player", f"use set {name}, in secrets.cfg")
        elif secret and not (known and known.get("stale")):
            git = _committed(server, x.file)
            if git:
                add(
                    "CFG-SECRET",
                    x,
                    f"{name} is in {x.file}, which Git does not ignore",
                    "move it to secrets.cfg, add that file to .gitignore, exec it from server.cfg",
                )
            elif git is None and x.file == "server.cfg":
                add(
                    "CFG-SECRET",
                    x,
                    f"{name} is in server.cfg",
                    "move it to secrets.cfg, which stays out of Git, and exec it from server.cfg",
                    level="warning",
                )
        if known:
            if known.get("stale"):
                add("CFG-STALE", x, f"{name}: {known['stale']}")
            elif known.get("only") and known["only"] != edition:
                add("CFG-EDITION", x, f"{name} exists on {known['only'].capitalize()} servers only", "remove it")
            elif value and known.get("values") and value.lower() not in known["values"]:
                add("CFG-VALUE", x, f"{name} does not accept {value!r}", "one of " + ", ".join(known["values"]))
            elif value and known.get("bool") and value.lower() not in ("true", "false", "0", "1"):
                add("CFG-VALUE", x, f"{name} is true or false, not {value!r}")
            elif "min" in known and not (re.fullmatch(r"-?\d+", value) and known["min"] <= int(value) <= known["max"]):
                add("CFG-VALUE", x, f"{name} is a number from {known['min']} to {known['max']}, not {value!r}")
            elif name.lower() == "sv_entitylockdown" and value.lower() == "full" and edition == "legacy":
                add("CFG-EDITION", x, "sv_entityLockdown full exists on Enhanced servers only", "use strict")
            elif name.lower() == "sv_statebagstrictmode" and x.name != "setr":
                add("CFG-VALUE", x, "sv_stateBagStrictMode is read by clients too", f"setr {name} {value}", level="warning")
        elif re.match(r"(?i)(sv_|onesync|net_|mumble_|con_|resources_)", name) or (x.name not in SETTERS and not any(name in text_of(r) for r in by)):
            close = difflib.get_close_matches(name.lower(), [*data["by_lower"], *data["commands_lower"]], 1, 0.75)
            real = data["by_lower"].get(close[0], close[0]) if close else ""
            if not any(re.search(r"GetConvar\w*\(\s*['\"]" + re.escape(name), text_of(r)) for r in by):
                add("CFG-UNKNOWN", x, f"the server does not know {name}", f"did you mean {real}?" if real else "check the spelling, or remove it")

        late = [
            r
            for r, at in started.items()
            if at < i and x is cfg.get(name) and x.name != "sets" and re.search(r"GetConvar\w*\(\s*['\"`]" + re.escape(name) + r"['\"`]", text_of(r))
        ]
        if late:
            add("CFG-ORDER", x, f"{name} is set after {late[0]} was started, which reads it", f"move this line above `ensure {late[0]}`")

    # game build and pools
    x = cfg.get("sv_enforceGameBuild")
    if x:
        value, builds = x.convar[1].lower(), data["builds"]
        build = game_build(value)
        if edition == "enhanced" and build not in builds["enhanced"]:
            add("CFG-BUILD", x, f"Enhanced runs build {builds['default']} only (or 1, the game without DLC), not {value}", "remove the line")
        elif edition == "legacy" and str(build) not in builds["legacy"]:
            add("CFG-BUILD", x, f"{value} is not a build clients can run", f"newest {builds['default']}; all: " + " ".join(builds["legacy"]))
    for x in cfg.commands("increase_pool_size"):
        pool, size = (x.args + ["", ""])[:2]
        pools = data["pools"][edition]
        limit = pools.get(pool)
        if limit is None:
            close = difflib.get_close_matches(pool, pools, 1, 0.6)
            add(
                "CFG-POOL",
                x,
                f"{pool or 'nothing'} is not a pool that can grow on {edition}",
                f"did you mean {close[0]}?" if close else f"fivemforge server setting increase_pool_size --edition {edition}",
            )
        elif not size.isdigit() or not 0 < int(size) <= limit:
            add("CFG-POOL", x, f"{pool} can grow by at most {limit}, not {size or 'nothing'}", f'increase_pool_size "{pool}" {limit}')

    # endpoints
    ends = endpoints(cfg)
    if {p for _, p in ends["tcp"]} != {p for _, p in ends["udp"]}:
        add(
            "CFG-ENDPOINT",
            (cfg.commands("endpoint_add_tcp", "endpoint_add_udp") or [None])[0],
            "TCP and UDP use different ports",
            "use the same port in both lines",
        )
    for kind in ("tcp", "udp"):
        rows = cfg.commands(f"endpoint_add_{kind}")
        if edition == "enhanced" and len(rows) > 1:
            add("CFG-ENDPOINT", rows[1], f"Enhanced accepts one {kind} endpoint", "remove the second line")

    # doors
    for x in cfg.commands("add_ace"):
        if len(x.args) >= 3 and x.args[0] in ("builtin.everyone", "group.user") and x.args[2] == "allow" and x.args[1] in ("command", "*"):
            add(
                "CFG-OPEN",
                x,
                f"{x.args[0]} may use every command",
                "give players single commands: add_ace builtin.everyone command.<name> allow",
                level="error",
            )
    for x in cfg.commands("add_ace"):
        name = x.args[0].removeprefix("resource.") if x.args else ""
        # the official recipes of the two cores have this line, and without it their groups stop working
        if x.args[1:3] == ["command", "allow"] and x.args[0].startswith("resource.") and name not in ("qb-core", "qbx_core"):
            runs = sorted(set(re.findall(r"\bExecuteCommand\(\s*\(*[\"'`](\w[\w-]*)", text_of(name)))) if name in by else []
            add(
                "CFG-OPEN",
                x,
                f"{name} may run every console command, also quit and add_principal" + (f"; its scripts run {', '.join(runs)}" if runs else ""),
                "one line per command it runs, then remove this one: "
                + "; ".join(f"add_ace resource.{name} command.{r} allow" for r in runs or ["<name>"]),
            )
    for name, bad, message, fix in (
        ("sv_scriptHookAllowed", ("true", "1"), "players may load Script Hook plugins, which most mod menus use", "set it to false"),
        ("sv_devMode", ("true", "1"), "sv_devMode gives everyone who joins developer tools", "remove it before the server goes public"),
        ("sv_exposePlayerIdentifiersInHttpEndpoint", ("true", "1"), "/players.json shows the identifiers of every player", "set it to false"),
    ):
        x = cfg.get(name)
        if x and public and x.convar[1].lower() in bad:
            add("CFG-OPEN", x, message, fix)
    locked: dict[str, set[str]] = {}
    for x in cfg.commands("add_convar_permission"):
        if len(x.args) != 3 or x.args[1] != "read":
            add(
                "CFG-GRANT",
                x,
                "add_convar_permission needs a resource, the word read and a convar",
                "add_convar_permission oxmysql read mysql_connection_string",
            )
        else:
            locked.setdefault(x.args[2], set()).add(x.args[0])
    for name, may in locked.items():
        for r in started:
            if r not in may and name in text_of(r):
                add("CFG-GRANT", cfg.lines[started[r]], f"{r} uses {name} but has no permission to read it", f"add_convar_permission {r} read {name}")
    x = cfg.get("rcon_password")
    if x and x.convar[1] and len(x.convar[1]) < 16:
        add(
            "CFG-OPEN",
            x,
            "the rcon password is short; rcon can be guessed from outside",
            "use 24 random characters, or remove it: a console or txAdmin needs no rcon",
        )
    dev = [r for r in started if (by[r].path / ".forge-dev-only").is_file()]
    if dev and (public or slots(cfg) > 10):
        add(
            "CFG-DEV",
            cfg.lines[started[dev[0]]],
            f"{dev[0]} is started on a server that is public or has more than 10 slots",
            ("fivemforge live remove" if dev[0] == "forge-live" else f"remove {dev[0]}") + ", or bind to 127.0.0.1 and set sv_maxClients 8",
        )

    # dependencies: the server refuses to start a resource whose manifest names one that is not there
    there = {*by, *(p for r in found if r.manifest_path for p in r.manifest.values("provide")), *SYSTEM_RESOURCES}
    for r, i in started.items():
        m = by[r].manifest if by[r].manifest_path else None
        for d in dict.fromkeys([*m.values("dependency"), *m.values("dependencie")] if m else []):
            if d not in there and not d.startswith("/"):
                add("CFG-DEPENDENCY", cfg.lines[i], f"{r} will not start: it depends on {d}, which is not in resources/",
                    f"fivemforge server add <server> {d} for a library of the forge, or put the resource there")

    if "ox_inventory" in started:
        from .libraries import BRIDGE, bridges, stale_bridge

        x, core = cfg.get("inventory:framework"), cfg.value("inventory:framework", "esx")
        again = "fivemforge server add <server> ox_inventory puts it there"
        own = next(iter(bridges(found)), None)
        if own and core != own and not any(n in started for n in BRIDGE):
            add("CFG-BRIDGE", x or cfg.lines[started["ox_inventory"]], f"ox_inventory works for {core}, but the framework of this server is {own}",
                f'setr inventory:framework "{own}" above `ensure ox_inventory`')
        if not (by["ox_inventory"].path / "modules/bridge" / core / "server.lua").is_file():
            add("CFG-BRIDGE", x, f"ox_inventory has no folder modules/bridge/{core}", again if core in bridges(found) else "fix the name")
        elif core in stale_bridge(found):
            add(
                "CFG-BRIDGE", x, f"modules/bridge/{core} in ox_inventory is not the same as the folder ox_inventory in {core}", again, level="warning"
            )

    x = cfg.get("sv_stateBagStrictMode")
    for r in started if x and x.convar[1].lower() in ("true", "1") else ():
        if keys := sorted(set(CLIENT_STATE.findall(text_of(r)))):
            add("CFG-STRICT", x, f"{r} writes states from the client, which strict mode refuses: {', '.join(keys[:8])}",
                "decide: look at what reads these keys and whether you use it, or leave strict mode off and let no server script trust a state of a player")

    # files, resources
    for x, name in cfg.missing:
        if name == "secrets.cfg":
            add(
                "CFG-FILE",
                x,
                "secrets.cfg is missing; it holds the licence key and passwords",
                "copy secrets.example.cfg to secrets.cfg and fill it in",
                level="info",
            )
        else:
            add("CFG-FILE", x, f"{name} does not exist", "fix the name or remove the line")
    for x in cfg.leaks:
        if x.name.lower() in data["commands_lower"] or x.name.lower() in data["by_lower"]:
            add("CFG-COMMENT", x, f"`{x.name} {' '.join(x.args)[:60]}` runs although it stands in a comment", "remove the ; from the comment")
    if "chat" in by and cfg.value("resources_useSystemChat", "true").lower() not in ("false", "0"):
        add(
            "CFG-CHAT",
            None,
            f"{by['chat'].path.relative_to(server).as_posix()} is skipped, the server's own chat runs",
            "delete the folder, or set resources_useSystemChat false",
        )
    seen: dict[str, Resource] = {}
    for r in found:
        if r.name in seen:
            add(
                "CFG-DUPLICATE",
                None,
                f"{r.name} exists twice: {seen[r.name].path.relative_to(server).as_posix()} and {r.path.relative_to(server).as_posix()}",
                "delete one",
            )
        seen.setdefault(r.name, r)
    return out

"""server, db, live and profile: server folders, running servers, databases, driving a server and a client, reading a profile."""
from __future__ import annotations

import difflib
import re
from pathlib import Path

from ..registry import arg, command, component
from ..resources import find_resources
from ..server import artifacts, cfg, database, is_server, locate_server, logs, process, quote, settings
from ..util import ForgeError, clip, dumps, fitting, read_text, short

component("fxserver", "server scan and server start on FiveM Legacy: the official server", lambda: artifacts.probe("legacy"), size="67 MB")(
    lambda **_: artifacts.install("legacy"))
component(
    "fxserver-enhanced",
    "server scan and server start on FiveM for GTAV Enhanced: the official server",
    lambda: artifacts.probe("enhanced"),
    size="84 MB",
)(lambda **_: artifacts.install("enhanced"))
component("mariadb", "db: a local MariaDB per server folder, and the real database in db check", database.probe, size="about 100 MB")(
    lambda **_: database.install()
)


def _server(a, words: list[str]) -> Path:
    if len(words) > 1:
        raise ForgeError(f"one server folder, not {len(words)} words: {' '.join(words)}", "quote a path with spaces")
    return locate_server(a.server or (words[0] if words else None))


@command(
    "server",
    "Create, check, start and drive a FiveM server folder; update its build, back it up and restore it",
    "server",
    args=[
        arg("action", choices=["create", "add", "scan", "start", "stop", "restart", "status", "run", "logs", "setting", "advisories", "artifacts",
                               "update", "backup", "restore", "linux", "devcopy", "deploy-plan", "push", "sync", "connect", "connections", "disconnect", "mailbox"]),
        arg(
            "words",
            nargs="*",
            metavar="folder | console command | name",
            help="run: the console command; setting: a convar; add: the server folder and the libraries; push/sync: saved connection name or user@host; connect/disconnect: address or saved name",
        ),
        arg("--server", metavar="DIR", help="server folder or git project (default: the one you are in, else the one started last)"),
        arg("--framework", choices=["none", "own", "ox", "esx", "qbcore", "qbox"], default="none",
            help="create: what the server is built on; own: a core of your own, `fivemforge new framework`, with ox_inventory"),
        arg("--edition", choices=["legacy", "enhanced"], help="create, scan, setting, artifacts (default: the folder's own, else legacy)"),
        arg("--name", metavar="TEXT", help="create: server name in /info.json; connect: the name to save it under"),
        arg("--port", type=int, metavar="N", help="create, devcopy: game port (30120); push, sync, mailbox, connect: SSH port (22)"),
        arg("--public", action="store_true", help="start, restart: let other computers in, when server.cfg listens on more than 127.0.0.1"),
        arg("--build", type=int, metavar="N", help="start, restart, scan: another installed server build"),
        arg("--install", metavar="BUILD", help="artifacts: recommended, latest, pinned or a number"),
        arg("--refresh", action="store_true", help="advisories: refetch; mailbox reload: run refresh first"),
        arg("--tail", type=int, metavar="N", help="logs, mailbox: the last N lines"),
        arg("--grep", metavar="TEXT", help="logs: only lines with TEXT"),
        arg("--file", metavar="LOG", help="logs: read this log instead, from txAdmin or a host"),
        arg("--wait", type=float, metavar="S", help="start, restart: seconds until ready (120); run: seconds to listen (5); mailbox: seconds to wait for the answer"),
        arg("--to", metavar="BUILD", help="update: recommended (default), latest, pinned, a number, or an archive you downloaded"),
        arg("--from", dest="source", metavar="ZIP", help="restore: the backup"),
        arg("--out", metavar="PATH", help="backup: folder or .zip to write (default inside .fivemforge); linux, devcopy, deploy-plan: folder; mailbox: folder or picture"),
        arg("--without", action="append", default=[], choices=["database", "resources"], help="backup, restore: leave this out"),
        arg("--txdata", metavar="DIR", help="backup: the data folder of txAdmin, found by itself when the server lies in it"),
        arg("--keep", type=int, metavar="N", help="backup: delete all but the newest N of this server in that folder"),
        arg("--daily", metavar="HH:MM", help="backup: make none now, write the script for it and the line that lets Windows run it every day"),
        arg("--undo", action="store_true", help="update, restore, push, mailbox push: revert"),
        arg("--dry-run", action="store_true", help="add, update, backup, restore, push, sync, mailbox push: only say what would happen"),
        arg("--link-streams", action="store_true", help="devcopy: link pure stream packs instead of copying"),
        arg("--keep-encrypted", action="store_true", help="devcopy: keep .fxap resources"),
        arg("--since", metavar="REF", help="deploy-plan: ref (HEAD~1)|working; push, mailbox: tag (live); sync: baseline (live)"),
        arg("--base", metavar="DIR", help="push, sync, connect, mailbox, deploy-plan: remote resources folder (default saved)"),
        arg("--info", metavar="URL", help="push, sync, connect, mailbox: /dynamic.json URL to wait for stop (or saved with the connection)"),
        arg("--test", dest="test_dir", metavar="DIR", help="push/sync/mailbox: rehearse in a local folder outside repo"),
        arg("--bridge", metavar="PATH", help="mailbox, deploy-plan: remote resource folder"),
        arg("--queue", metavar="DIR", help="mailbox serve: local queue. Reuse it for compare, push, reload, status or players"),
        arg("--if-head", metavar="SHA", help="mailbox push: require this exact reviewed to_commit before any transfer"),
        arg("--code", metavar="TEXT", help="mailbox lua/sql/client-lua: code or SQL"),
        arg("--width", type=int, metavar="PX", help="mailbox client-shot: width (1280)"),
        arg("--replicated", action="store_true", help="mailbox convar: replicate to clients"),
        arg("--force", action="store_true", help="devcopy: renew a copy the forge made; deploy-plan: into a folder with files; push, mailbox: write over changes made on the server"),
        arg("--full", action="store_true", help="scan, logs, restore, deploy-plan, push, sync, mailbox: every row"),
        arg("--user", metavar="NAME", help="connect: SFTP account name (default: address, ssh config, then this PC's account)"),
        arg("--host", metavar="HOST", help="connect: server address (host[:port]); alternative to the first word"),
        arg("--note", metavar="TEXT", help="connect: what this server is or whose it is"),
        arg("--default", action="store_true", help="connect: make this connection the project's active one"),
        arg("--all", dest="all_files", action="store_true", help="sync: every resource file, not just --since changes"),
        arg("--apply", action="store_true", help="sync: write merges/changes into work copy; conflicts get markers"),
        arg("--panel", metavar="URL", help="connect: host panel URL or its /server/<id>/activity page"),
        arg("--panel-server", "--panel-id", dest="panel_server", metavar="ID", help="connect: server short id from the panel URL"),
        arg("--panel-key", metavar="KEY", help="connect: panel Client API key (kept local, never printed)"),
        arg("--panel-key-prompt", action="store_true", help="connect: prompt panel API key hidden"),
        arg("--panel-key-env", metavar="VAR", help="connect: env var with panel API key"),
        arg("--panel-full-hours", type=float, metavar="H", help="connect/sync: full read hours (24; 0 off)"),
        arg("--no-activity", action="store_true", help="sync: every tracked file, ignore panel feed"),
        arg("--include-untracked", action="store_true", help="sync --all: also compare ignored/untracked packs"),
    ],
    examples=[
        "fivemforge server create myserver --framework qbox",
        "fivemforge server add myserver oxmysql ox_lib ox_inventory",
        "fivemforge server scan myserver",
        "fivemforge server start myserver",
        "fivemforge server run ensure shop",
        "fivemforge server logs --tail 40",
        "fivemforge server setting sv_entityLockdown",
        "fivemforge server backup myserver --out D:/backups",
        "fivemforge server update C:/FXServer/server --dry-run",
        "fivemforge server connect user@host --base /resources",
        "fivemforge server push --dry-run",
        "fivemforge server sync --apply",
    ],
    notes="scan needs no licence key and listens on this PC only. start needs the owner's key in secrets.cfg; the forge never asks for it and "
    "never prints it. start uses the endpoints of server.cfg: 127.0.0.1 is this PC alone, anything else lets others in and needs --public.",
)
def server(a) -> dict:
    if a.action != "mailbox" and (a.if_head or a.queue):
        raise ForgeError("--if-head and --queue are mailbox options", "use server mailbox push",
                         next="fivemforge capabilities server mailbox push")
    return globals()["_" + a.action.replace("-", "_")](a)


def _create(a) -> dict:
    from ..server import create

    if len(a.words) != 1:
        raise ForgeError("name one new folder", "fivemforge server create <folder> --framework qbox", next="fivemforge server create myserver")
    return create.create(Path(a.words[0]), a.framework, a.edition or "legacy", a.name, a.port or 30120)


def _add(a) -> dict:
    from ..server import libraries

    words = list(a.words)
    folder = Path(words.pop(0)) if words and is_server(Path(words[0])) else locate_server(a.server)
    return libraries.add(folder.resolve(), words, a.dry_run)


def _scan(a) -> dict:
    from ..server import scan

    if len(a.words) > 1:
        raise ForgeError("one folder", "a server folder, a resources folder or a resource; quote a path with spaces")
    target = Path(a.words[0]) if a.words else locate_server(a.server)
    edition = a.edition or (settings(target)["edition"] if target.is_dir() and is_server(target) else "legacy")
    out = scan.scan(target, edition, a.build)
    rows = out.pop("findings")
    errors = sum(f["level"] == "error" for f in rows)
    return {
        "ok": not errors,
        **out,
        "errors": errors,
        "findings": clip(rows, 10**6 if a.full else 40, "fix these first, or --full"),
        "next": f"fivemforge check {quote(target)}" + (" --edition enhanced" if edition == "enhanced" else ""),
    }


def _start(a) -> dict:
    return process.start(_server(a, a.words), a.wait if a.wait is not None else 120, a.build, a.public)


def _stop(a) -> dict:
    return process.stop(_server(a, a.words))


def _restart(a) -> dict:
    folder = _server(a, a.words)
    was = process.state(folder)
    public = a.public or was["running"] and bool(was.get("public"))  # a person opened the one that runs
    if not public:
        process.need_consent(folder, cfg.parse(folder))  # before the running one is gone
    process.stop(folder)
    return process.start(folder, a.wait if a.wait is not None else 120, a.build, public)


def _status(a) -> dict:
    return process.status(_server(a, a.words))


def _run(a) -> dict:
    if not a.words:
        raise ForgeError("no console command", "fivemforge server run ensure <resource>", next="fivemforge server run status")
    return process.run(
        locate_server(a.server), " ".join(f'"{w}"' if " " in w else w for w in a.words) if len(a.words) > 1 else a.words[0], a.wait or 5
    )


def _logs(a) -> dict:
    if a.file:
        p = Path(a.file)
        if not p.is_file():
            raise ForgeError(f"no such file: {a.file}", "give a server log, for example txData/default/logs/fxserver.log")
        lines, where = read_text(p).splitlines(), str(p)
    else:
        folder = _server(a, a.words)
        lines, where = process.read_log(folder), str(folder / ".fivemforge" / "server.log")
        if not lines:
            return {"log": where, "note": "no log yet", "next": f"fivemforge server start {quote(folder)}"}
    if a.grep:
        lines = [x for x in lines if a.grep.lower() in x.lower()]
    out: dict = {"log": where, "lines": len(lines)}
    if a.tail or a.grep:
        text = [short(logs.strip(x), 300) for x in lines[-(a.tail or 60) :]]
        out["text"] = text[-fitting(text[::-1], a.tail, 60) :]
        return out
    found = logs.problems(lines, 10**6)
    end = {"last": [short(logs.strip(x), 200) for x in lines[-8:]]}
    left = 7000 - len(dumps({**out, **found, "items": [], **end}).encode())
    if not a.full and (more := len(found["items"]) - (n := fitting(found["items"], None, 20, max(1500, left)))) > 0:
        found |= {"items": found["items"][:n], "not_shown": more}
    return {"ok": not found["errors"], **out, **found, **end}


def _setting(a) -> dict:
    """What a server.cfg name is, its default and whether it still does something."""
    d = cfg.facts()
    edition = a.edition
    if not a.words:
        rows = {
            k: short(v["note"], 90)
            for k, v in d["convars"].items()
            if v["note"] and not v.get("stale") and v.get("only") in (None, edition or "legacy")
        }
        return {"settings": rows, "next": "fivemforge server setting <name>"}
    out = {}
    for w in a.words:
        name = d["by_lower"].get(w.lower())
        if name:
            v = d["convars"][name]
            out[name] = {
                **{k: v[k] for k in ("default", "note", "values", "stale") if v.get(k)},
                **({"range": [v["min"], v["max"]]} if "min" in v else {}),
                **({"only_on": v["only"]} if v.get("only") else {}),
            }
        elif w.lower() in d["commands_lower"]:
            out[w] = {"kind": "command", **({"only_on": d["commands_lower"][w.lower()]} if d["commands_lower"][w.lower()] else {})}
            if w.lower() == "increase_pool_size":
                out[w].update(use='increase_pool_size "TxdStore" 5000', largest_increase=d["pools"][edition or "legacy"])
        elif (m := re.fullmatch(r"ratelimiter_(\w+)_(rate|burst)", w.lower())) and (
            real := next((k for k in d["limiters"] if k.lower() == m[1]), None)
        ):
            rate, burst, note = d["limiters"][real]
            out[f"rateLimiter_{real}_{m[2]}"] = {"default": rate if m[2] == "rate" else burst, "note": f"per second and burst {rate}/{burst}: {note}"}
        else:
            part = [k for k in d["convars"] if w.lower() in k.lower()]
            close = part or [d["by_lower"].get(x, x) for x in difflib.get_close_matches(w.lower(), [*d["by_lower"], *d["commands_lower"]], 5, 0.6)]
            out[w] = {"unknown": True, "close": close[:12]}
    return {"ok": not all(v.get("unknown") for v in out.values()), "settings": out, "source": d["about"]}


def _advisories(a) -> dict:
    from ..server import advisories

    if a.refresh:
        advisories.refresh()
    folder = locate_server(a.server or (a.words[0] if a.words else None)) if (a.server or a.words) else None
    return advisories.report(find_resources(folder / "resources") if folder and (folder / "resources").is_dir() else None)


def _artifacts(a) -> dict:
    if a.install:
        edition = a.edition or "legacy"
        return artifacts.install(edition, artifacts.resolve(edition, a.install.lower()))
    return artifacts.overview(a.edition)


def _update(a) -> dict:
    from ..server import update

    folder = Path(_folder(a, "fivemforge server update myserver --dry-run"))
    if a.undo:
        return update.undo(folder, a.edition, a.dry_run)
    return update.update(folder, a.to, a.edition, locate_server(a.server) if a.server and a.words else None, a.dry_run)


def _backup(a) -> dict:
    from ..server import backup, host

    if a.daily:
        return host.daily(_server(a, a.words), a.daily, a.out, a.keep, a.txdata, a.without)
    return backup.backup(_server(a, a.words), a.out, a.without, a.txdata, a.keep, a.dry_run)


def _restore(a) -> dict:
    from ..server import backup

    if a.undo:
        return backup.undo(_server(a, a.words), a.dry_run)
    return backup.restore(Path(_folder(a, "fivemforge server restore myserver --from <zip> --dry-run")), a.source, a.without, a.dry_run, a.full)


def _linux(a) -> dict:
    from ..server import host

    return host.linux(a.out)


def _devcopy(a) -> dict:
    from ..server import devcopy as dc

    if not a.words or not a.out:
        raise ForgeError("server devcopy needs <source> and --out <folder>", "fivemforge server devcopy <src> --out <dest> [--link-streams]")
    return dc.devcopy(a.words[0], a.out, link_streams=a.link_streams, keep_encrypted=a.keep_encrypted, port=a.port or 30120, force=a.force)


def _deploy_plan(a) -> dict:
    from ..server import devcopy as dc

    if len(a.words) > 1 or (a.words and a.server):
        raise ForgeError("deploy-plan needs one repository", "quote a path with spaces and give it once")
    repo = a.words[0] if a.words else a.server or "."
    return dc.deploy_plan(repo, since=a.since or "HEAD~1", out=a.out, full=a.full, force=a.force,
                          base=a.base or "/resources", bridge_path=a.bridge)


def _push(a) -> dict:
    from ..server import connections
    from ..server import push as spush

    target = a.words[0] if a.words else ""
    repo = Path(a.server) if a.server else Path(".")
    cfg = connections.resolve_for(repo, target, base=a.base or "", info=a.info or "", port=a.port,
                                  allow_missing=bool(a.test_dir or a.dry_run or a.base), remember_used=not a.test_dir)
    return spush.push(
        repo,
        cfg["name"] or cfg["target"],
        base=cfg["base"],
        info=cfg["info"],
        port=cfg["port"],
        since=a.since or "live",
        undo=a.undo,
        force=a.force,
        test_dir=a.test_dir,
        dry_run=a.dry_run,
        full=a.full,
    )


def _sync(a) -> dict:
    from ..server import sync as ssync

    if len(a.words) > 1:
        raise ForgeError(f"one target, not {len(a.words)} words: {' '.join(a.words)}", "fivemforge server sync [connection|user@host]")
    repo = Path(a.server) if a.server else Path(".")
    return ssync.sync(
        repo,
        a.words[0] if a.words else "",
        base=a.base or "",
        info=a.info or "",
        port=a.port,
        since=a.since or "live",
        all_files=a.all_files,
        apply=a.apply,
        test_dir=a.test_dir,
        full=a.full,
        no_activity=bool(a.no_activity),
        panel_full_hours=a.panel_full_hours,
        include_untracked=bool(a.include_untracked),
    )


def _connect(a) -> dict:
    from ..server import connections

    if len(a.words) > 1:
        raise ForgeError(f"one address, not {len(a.words)} words: {' '.join(a.words)}", "fivemforge server connect user@host --base /resources")
    repo = Path(a.server) if a.server else Path(".")
    if not repo.is_dir():
        raise ForgeError(f"no folder {repo}", "run inside the project or pass --server <project folder>")
    return connections.connect(
        repo,
        a.words[0] if a.words else "",
        user=a.user or "",
        host=a.host or "",
        port=a.port,
        base=a.base or "",
        info=a.info or "",
        name=a.name or "",
        default=bool(a.default),
        note=a.note or "",
        panel=a.panel or "",
        panel_server=a.panel_server or "",
        panel_key=a.panel_key or "",
        panel_key_env=a.panel_key_env or "",
        panel_key_prompt=bool(a.panel_key_prompt),
        panel_full_hours=a.panel_full_hours,
    )


def _connections(a) -> dict:
    from ..server import connections

    if a.words:
        raise ForgeError("connections takes no names", "fivemforge server connections lists them; server connect adds one; server disconnect <name> removes one")
    repo = Path(a.server) if a.server else Path(".")
    return connections.listing(repo)


def _disconnect(a) -> dict:
    from ..server import connections

    if len(a.words) != 1:
        raise ForgeError("disconnect needs one saved connection name", "fivemforge server connections lists them")
    repo = Path(a.server) if a.server else Path(".")
    return connections.disconnect(repo, a.words[0])


def _mailbox(a) -> dict:
    from ..server import connections
    from ..server import mailbox as mb
    from ..server.mailops import OPERATIONS

    if not a.words or a.words[0] not in OPERATIONS:
        got = a.words[0] if a.words else "none"
        raise ForgeError(
            f"server mailbox needs a subcommand ({got!r})",
            f"choose from {', '.join(OPERATIONS)}",
            next="fivemforge capabilities server mailbox",
        )
    sub = a.words[0]
    rest = list(a.words[1:])
    if a.if_head and sub != "push":
        raise ForgeError("--if-head is for mailbox push", "compare first and pass the resulting to_commit to push")
    if a.dry_run and sub != "push":
        raise ForgeError("mailbox --dry-run is only for push", "use mailbox compare for a read-only comparison",
                         next="fivemforge capabilities server mailbox")
    repo = Path(a.server) if a.server else Path(".")
    if a.queue and sub != "serve":
        from ..server.mailqueue import submit

        if a.base or a.bridge or a.test_dir or a.port or (rest and (sub != "reload" or "@" in rest[0])):
            raise ForgeError("the queue already has a target, port, base and bridge", "use those options on mailbox serve only")
        job = {"op": sub}
        if sub in ("compare", "push"):
            if sub == "push" and a.dry_run:
                return mb.push_live(repo, base="resources", since=a.since or "live", undo=a.undo, dry_run=True,
                                    if_head=a.if_head, full=a.full)
            job.update(repo=str(repo.resolve()), since=a.since or "live", undo=a.undo, full=a.full,
                       force=a.force, if_head=a.if_head)
        elif sub == "reload":
            job.update(args={"resources": rest, "refresh": a.refresh}, force=a.force)
            if a.server:
                job["repo"] = str(repo.resolve())
        return submit(a.queue, job, wait=a.wait if a.wait is not None else 180)
    if sub == "init":
        return mb.init_resource(a.out or ".", force=a.force)
    known = connections.read(repo)["connections"]
    if a.test_dir and rest and "@" not in rest[0] and rest[0] not in known and sub in ("reload", "convar", "client-shot", "client-lua"):
        target = ""
        args_rest = rest
    else:
        target = rest[0] if rest else ""
        args_rest = rest[1:]
    if sub in ("push", "compare") and args_rest:
        raise ForgeError(f"unexpected arguments to mailbox {sub}", "give the repository with --server and the Git ref with --since")
    cfg = connections.resolve_for(repo, target, base=a.base or "", info=a.info or "", port=a.port,
                                  allow_missing=bool(a.test_dir), remember_used=not a.test_dir)
    target, base_arg, port = cfg["target"], cfg["base"], cfg["port"]
    if sub == "push":
        return mb.push_live(
            repo,
            target,
            base=base_arg,
            bridge=a.bridge,
            port=port,
            since=a.since or "live",
            undo=a.undo,
            force=a.force,
            dry_run=a.dry_run,
            if_head=a.if_head,
            test_dir=a.test_dir,
            timeout=float(a.wait or 45),
            full=a.full,
        )
    if sub == "serve":
        if not a.queue:
            raise ForgeError("server mailbox serve needs --queue <folder>", "fivemforge server mailbox serve user@host --base /resources --queue queue")
        with mb.MailboxSession(target, base=base_arg, bridge=a.bridge, port=port, test_dir=a.test_dir, repo=repo) as mbox:
            return mbox.serve_queue(a.queue, repo_dir=a.server)
    with mb.MailboxSession(target, base=base_arg, bridge=a.bridge, port=port, test_dir=a.test_dir, repo=repo) as mbox:
        if sub == "compare":
            return mbox.compare(repo, since=a.since or "live", undo=a.undo, full=a.full)
        if sub == "status":
            return mbox.call("status", {}, float(a.wait or 30))
        if sub == "players":
            return mbox.call("players", {}, float(a.wait or 30))
        if sub == "console":
            return mbox.call("console", {"tail": a.tail or 80}, float(a.wait or 30))
        if sub == "lua":
            if not a.code:
                raise ForgeError("server mailbox lua needs --code \"<lua>\"", 'fivemforge server mailbox lua user@host --base /resources --code "return 1"')
            return mbox.call("lua", {"code": a.code}, float(a.wait or 30))
        if sub == "sql":
            if not a.code:
                raise ForgeError("server mailbox sql needs --code \"SELECT ...\"", 'fivemforge server mailbox sql user@host --base /resources --code "SELECT 1"')
            return mbox.call("sql", {"query": a.code}, float(a.wait or 30))
        if sub == "convar":
            if not args_rest:
                raise ForgeError(
                    "server mailbox convar needs <name> [value]",
                    "fivemforge server mailbox convar user@host shop_tax [7] --base /resources",
                )
            payload: dict = {"name": args_rest[0]}
            if len(args_rest) > 1:
                payload["value"] = " ".join(args_rest[1:])
                payload["replicated"] = bool(a.replicated)
            return mbox.call("convar", payload, float(a.wait or 30))
        if sub == "reload":
            return mbox.reload_resources(
                args_rest,
                repo_dir=a.server,
                refresh=bool(a.refresh),
                force=bool(a.force),
                timeout=float(a.wait or 45),
            )
        if sub == "client-shot":
            player = int(args_rest[0]) if args_rest and args_rest[0].isdigit() else None
            return mbox.client_shot(player, a.out or "", width=a.width or 1280, force=bool(a.force), timeout=float(a.wait or 30))
        if not a.code:
            raise ForgeError("server mailbox client-lua needs --code \"<lua>\"", 'fivemforge server mailbox client-lua user@host --base /resources --code "return 1"')
        player = int(args_rest[0]) if args_rest and args_rest[0].isdigit() else None
        return mbox.call("client_lua", {"player": player, "code": a.code}, float(a.wait or 30))


def _folder(a, example: str) -> str:
    """One folder that may hold something else than a server, or nothing yet."""
    if len(a.words) > 1:
        raise ForgeError(f"one folder, not {len(a.words)} words: {' '.join(a.words)}", "quote a path with spaces", next=example)
    return a.words[0] if a.words else a.server or str(locate_server(None))


# ---- db --------------------------------------------------------------------------------------------------------------------


@command(
    "db",
    "A local MariaDB for a server folder, and a check for .sql files",
    "server",
    args=[
        arg("action", choices=["check", "start", "stop", "status", "import", "query", "dump"]),
        arg("words", nargs="*", metavar="folder | file.sql | SQL", help="check: .sql files in import order; import: the files; query: one SQL text"),
        arg("--server", metavar="DIR", help="server folder (default: the one you are in, else the one started last)"),
        arg("--port", type=int, metavar="N", help="start: port (default the first free one from 3306)"),
        arg("--out", metavar="FILE", help="dump: file to write"),
        arg("--limit", type=int, default=50, metavar="N", help="query: rows to print (default 50)"),
    ],
    examples=[
        "fivemforge db check sql/shop.sql",
        "fivemforge db start myserver",
        "fivemforge db import myserver sql/01_qbox.sql",
        'fivemforge db query "SELECT * FROM players LIMIT 5" --server myserver',
        "fivemforge db dump myserver",
    ],
    notes="The database listens on 127.0.0.1 with a generated password that stands only in the server's secrets.cfg. "
    "Databases on other machines are never touched. check needs no database: it runs the file in the simulator, and in MariaDB "
    "when that is installed.",
)
def db(a) -> dict:
    words = list(a.words)
    if a.action == "check":
        if not words:
            raise ForgeError("no .sql file", "fivemforge db check sql/shop.sql", next="fivemforge db check <file.sql>")
        return database.check([_sql_file(w) for w in words])
    named = a.server or (words.pop(0) if words and (is_server(Path(words[0])) or a.action not in ("import", "query")) else None)
    folder = locate_server(named)
    if a.action == "import":
        if not words:
            raise ForgeError("no .sql file", "fivemforge db import <server> <file.sql> ...", next=f"fivemforge db status {quote(folder)}")
        return database.load(folder, [_sql_file(w, folder) for w in words])
    if a.action == "query":
        if len(words) != 1:
            raise ForgeError("one SQL text in quotes", 'fivemforge db query "SHOW TABLES"', next='fivemforge db query "SHOW TABLES"')
        return database.query(folder, words[0], max(1, a.limit))
    if words:
        raise ForgeError(f"not understood: {' '.join(words)}", f"fivemforge db {a.action} <server folder>; quote a path with spaces")
    if a.action == "start":
        return database.start(folder, a.port)
    if a.action == "dump":
        return database.dump(folder, Path(a.out) if a.out else None)
    return {"stop": database.stop, "status": database.status}[a.action](folder)


def _sql_file(name: str, folder: Path | None = None) -> Path:
    for p in (Path(name), *([folder / name] if folder else [])):
        if p.is_file():
            return p.resolve()
    raise ForgeError(f"no such file: {name}", "give the path of a .sql file")


# ---- live, profile -----------------------------------------------------------------------------------------------------------


@command(
    "live",
    "Drive a dev server and connected game: Lua, restarts, look raycast, place props, pins, orbit shots, handling, perf",
    "server",
    args=[
        arg(
            "action",
            choices=[
                "install", "remove", "status", "players", "lua", "restart", "errors",
                "where", "look", "entities", "entity", "tp", "spawn", "clear",
                "handling", "shot", "orbit", "pins", "ui", "attach", "ped", "place", "perf",
            ],
        ),
        arg(
            "words",
            nargs="*",
            metavar="what",
            help="lua: code, or --file; restart: res; entity: net; tp/orbit: x y z; spawn/attach/ped: model; place: MODEL/edit N/set/snap/undo/confirm/cancel/remove/clear/list/load FILE; handling: f=v",
        ),
        arg("--file", metavar="PATH", help="lua: read the code from a file instead of quotes"),
        arg("--server", metavar="DIR", help="server folder (default: cwd or last started)"),
        arg("--player", type=int, metavar="ID", help="player id (default first); lua: run on client"),
        arg("--kind", choices=["vehicle", "ped", "object"], help="entities: filter kind"),
        arg("--model", metavar="NAME", help="entities: filter model"),
        arg("--near", type=float, metavar="M", help="entities: within M metres of player"),
        arg("--script", action="store_true", help="entities: script-created only"),
        arg("--at", nargs=3, type=float, metavar=("X", "Y", "Z"), help="spawn/shot/ped/place: world position"),
        arg("--look", nargs=3, type=float, metavar=("X", "Y", "Z"), help="shot: camera target"),
        arg("--radius", type=float, default=12.0, metavar="M", help="orbit: camera distance (12)"),
        arg("--height", type=float, default=2.5, metavar="M", help="orbit: height above target (2.5)"),
        arg("--clear", action="store_true", help="pins/attach/ped: clear after fetching or remove preview"),
        arg("--bone", default="PH_R_Hand", metavar="BONE", help="attach: bone name or id (PH_R_Hand)"),
        arg("--pos", nargs=3, type=float, default=None, metavar=("X", "Y", "Z"), help="attach: position offset"),
        arg("--rot", nargs=3, type=float, default=None, metavar=("X", "Y", "Z"), help="attach: rotation offset; place: pitch roll yaw"),
        arg("--heading", type=float, help="place: yaw in degrees instead of --rot"),
        arg("--scenario", default="", metavar="NAME", help="ped: WORLD_* scenario to play"),
        arg("--anim", default="", metavar="DICT CLIP", help="ped: 'dict clip' animation to play"),
        arg("--page", default="", metavar="TEXT", help="ui: NUI page URL/title filter"),
        arg("--port", type=int, default=13172, metavar="N", help="ui: CEF DevTools port (13172)"),
        arg("--enter", action="store_true", help="spawn: seat player in vehicle"),
        arg("--seconds", type=float, metavar="S", help="restart (3), perf (10), lua (15)"),
        arg("--force", action="store_true", help="write over a picture the forge did not make"),
        arg("--width", type=int, default=1600, metavar="PX", help="shot/orbit/attach/ped: width (1600)"),
        arg("--out", metavar="PATH", help="shot/attach/ped/ui: file; orbit/pins: folder; perf: recording; place list: new JSON file"),
        arg("--limit", type=int, metavar="N", help="max rows for entities (30) or place (8)"),
    ],
    examples=[
        "fivemforge live install myserver",
        "fivemforge live look",
        "fivemforge live orbit 215.8 -810.1 30.7 --out orbit_shots",
        "fivemforge live pins --clear",
        "fivemforge live place prop_roadcone02a --heading 90",
        "fivemforge live place list --out scene.json",
        "fivemforge live shot --at 215 -820 33 --look 215 -810 31 --out shot.jpg",
        "fivemforge live perf --seconds 20",
    ],
    notes="Only for loopback unlisted dev servers with <= 10 slots. `live remove` before going public.",
)
def live(a) -> dict:
    from ..server import live as link

    words = list(a.words)
    if a.action == "ui":
        return _live_ui(link, a, words)
    if a.action in ("install", "remove", "status", "players", "errors"):
        folder = _server(a, words)
        if a.action in ("install", "remove"):
            return getattr(link, a.action)(folder)
        return link.errors(folder) if a.action == "errors" else link.call(folder, a.action)
    folder = locate_server(a.server)
    return globals()["_live_" + a.action](link, folder, a, words)


def _one(words: list[str], what: str, example: str) -> str:
    if len(words) != 1:
        raise ForgeError(f"give {what}", example, next=example)
    return words[0]


def _numbers(words: list[str]) -> list[float]:
    try:
        return [float(w.strip(",")) for w in words]
    except ValueError:
        raise ForgeError(f"not coordinates: {' '.join(words)}", "fivemforge live tp 215.8 -810.1 30.7, live tp waypoint, live tp player 2") from None


def _live_lua(link, folder, a, words) -> dict:
    if a.file:
        if words:
            raise ForgeError("give the Lua code in quotes or --file, not both", "fivemforge live lua --file probe.lua")
        path = Path(a.file)
        if not path.is_file():
            raise ForgeError(f"no file {a.file}", "give the Lua code in quotes, or a path of a file with it: fivemforge live lua --file probe.lua")
        code = read_text(path).strip()
        if not code:
            raise ForgeError(f"{path.name} is empty", "write the Lua code into it, or give it in quotes")
    else:
        code = _one(words, "the Lua code in quotes", 'fivemforge live lua "GetNumPlayerIndices()"')
    wait = a.seconds or 15
    r = link.call(folder, "lua", {"code": code, "side": "client" if a.player else "server", "player": a.player, "seconds": wait}, timeout=wait + 30)
    if r.get("error"):
        return {
            "ok": False,
            "side": f"player {a.player}" if a.player else "server",
            "error": r["error"],
            **({"printed": r["printed"]} if r.get("printed") else {}),
            "exit": 1,
        }
    values = r.get("values") or []
    return {
        "side": f"player {a.player}" if a.player else "server",
        "result": values[0] if len(values) == 1 else values,
        **({"printed": r["printed"]} if r.get("printed") else {}),
    }


def _live_restart(link, folder, a, words) -> dict:
    return link.restart(folder, _one(words, "one resource", "fivemforge live restart <resource>"), a.seconds or 3)


def _live_where(link, folder, a, words) -> dict:
    r = link.call(folder, "where", {"player": a.player})
    p = r["pos"]
    return {**r, "vector4": f"vector4({p['x']}, {p['y']}, {p['z']}, {r['heading']})"}


def _live_look(link, folder, a, words) -> dict:
    from .. import vanilla
    r = link.call(folder, "look", {"player": a.player})
    p = r["pos"]
    if r.get("entity") and isinstance(r["entity"].get("model"), int):
        ent = _model_names([r["entity"]])[0]
        if str(ent["model"]).startswith("0x") and vanilla.ready():
            names = vanilla.names(r["entity"]["model"])
            if names:
                ent["model"] = names[0]["name"]
        r["entity"] = ent
    return {**r, "vector3": f"vector3({p['x']}, {p['y']}, {p['z']})"}


def _model_names(rows: list[dict]) -> list[dict]:
    """Model hashes with the name the game data has for them."""
    from .. import data
    from ..maps.models import names as props
    from ..util import joaat
    from ..vehicles.data import base

    wanted = {r["model"] for r in rows if isinstance(r.get("model"), int)}
    known: dict[int, str] = {}
    for names in (lambda: (n for n, _ in data.names()), lambda: base()["variations"], lambda: props().values()):  # the last two come with the forge
        if wanted <= known.keys():
            break
        for n in names():  # the first list that knows a hash has the usual spelling
            if (h := joaat(n)) in wanted:
                known.setdefault(h, n)
    return [{**r, "model": known.get(r["model"], f"0x{r['model']:08X}")} if isinstance(r.get("model"), int) else r for r in rows]


def _live_entities(link, folder, a, words) -> dict:
    if words:
        raise ForgeError(
            f"not understood: {' '.join(words)}", "fivemforge live entities --kind vehicle --near 50", next="fivemforge live entities --kind vehicle"
        )
    near = {"near": a.player or (link.call(folder, "players")["players"] or [{}])[0].get("id"), "radius": a.near} if a.near else {}
    r = link.call(folder, "entities", {"kind": a.kind, "model": a.model, "script": a.script, "limit": a.limit if a.limit is not None else 30, **near})
    return {"count": r["count"], "entities": _model_names(r["entities"]), "next": "fivemforge live entity <net>"}


def _live_entity(link, folder, a, words) -> dict:
    net = _one(words, "one network id", "fivemforge live entities")
    if not net.isdigit():
        raise ForgeError(f"{net} is no network id", "`fivemforge live entities` lists them as net", next="fivemforge live entities")
    return _model_names([link.call(folder, "entity", {"net": int(net)})])[0]


def _live_tp(link, folder, a, words) -> dict:
    if words == ["waypoint"]:
        where = {"waypoint": True}
    elif len(words) == 2 and words[0] == "player" and words[1].isdigit():
        where = {"to": int(words[1])}
    else:
        n = _numbers(words)
        if len(n) not in (2, 3, 4):
            raise ForgeError("give x y, x y z or x y z heading", "fivemforge live tp 215.8 -810.1 30.7", next="fivemforge live tp waypoint")
        where = dict(zip(("x", "y", "z", "heading"), n))
    return link.call(folder, "tp", {"player": a.player, **where}, timeout=60)


def _live_spawn(link, folder, a, words) -> dict:
    model = _one(words, "one model name", "fivemforge live spawn sultan")
    at = dict(zip(("x", "y", "z"), a.at)) if a.at else {}
    return {
        **_model_names([link.call(folder, "spawn", {"model": model, "player": a.player, "enter": a.enter, **at}, timeout=90)])[0],
        "undo": "fivemforge live clear",
    }


def _live_clear(link, folder, a, words) -> dict:
    return link.call(folder, "clear")


def _handling_field(name: str) -> dict:
    """Class and kind of a field that scripts can change. `Class.field` chooses where two classes have the same name."""
    from ..vehicles import data, handling

    chosen, _, field = name.rpartition(".")
    code, owner = handling.field_kind(field)
    if chosen and code != "flags":
        code = data.table("schema")["structs"].get(chosen, {}).get(field)
    kind = {"f": "float", "u8": "int", "u32": "int", "flags": "int", "v3": "vector"}.get(code)
    if not kind or chosen and code == "flags" and chosen != owner:
        raise ForgeError(
            f"{name} cannot be changed while the game runs",
            "scripts reach numbers, vectors and flags, no lists and no names; edit handling.meta for the others",
            next="fivemforge guide handling",
        )
    return {"class": chosen or owner, "kind": kind}


def _live_handling(link, folder, a, words) -> dict:
    get, new, fields = [], {}, {}
    for w in words:
        field, eq, value = w.partition("=")
        fields[field] = _handling_field(field)
        if not eq:
            get.append(field)
            continue
        try:
            parts = [float(x) for x in value.split(",")] if not value.lower().startswith("0x") else [int(value, 16)]
        except ValueError:
            raise ForgeError(f"{field}: {value!r} is not a number", f"{field}=1.25, a vector as {field}=0,0,-0.1") from None
        vector = fields[field]["kind"] == "vector"
        if len(parts) != (3 if vector else 1):
            raise ForgeError(f"{field} takes {'three numbers' if vector else 'one number'}", "vecCentreOfMassOffset=0,0,-0.1")
        new[field] = dict(zip("xyz", parts)) if len(parts) == 3 else parts[0]
    if not words:
        get = [
            "fMass",
            "fInitialDragCoeff",
            "fDriveBiasFront",
            "nInitialDriveGears",
            "fInitialDriveForce",
            "fDriveInertia",
            "fInitialDriveMaxFlatVel",
            "fBrakeForce",
            "fBrakeBiasFront",
            "fSteeringLock",
            "fTractionCurveMax",
            "fTractionCurveMin",
            "fTractionLossMult",
            "fSuspensionForce",
            "fSuspensionRaise",
            "fAntiRollBarForce",
        ]
        fields = {f: _handling_field(f) for f in get}
    r = link.call(folder, "handling", {"player": a.player, "get": get, "set": new, "fields": fields})
    out = {"vehicle": r["model"], **({"fields": r["fields"]} if r.get("fields") else {}), **({"changed": r["changed"]} if r.get("changed") else {})}
    refused = [f for f, x in (r.get("changed") or {}).items() if not x.get("taken")]
    if refused:
        out.update(ok=False, not_taken=refused)
        if any(fields[f]["class"] != "CHandlingData" for f in refused):
            out["fix"] = "a field of another class needs a vehicle whose handling.meta has that class; F8 says `No such field` for it"
    if new:
        out["note"] = (
            "only this vehicle until it is gone; some values are read once when a vehicle is created. "
            "Keep what feels right in handling.meta: fivemforge vehicle"
        )
    return out


def _live_shot(link, folder, a, words) -> dict:
    out = Path(a.out) if a.out else None
    if out and out.suffix.lower() not in (".jpg", ".jpeg", ".png"):
        raise ForgeError(f"{a.out}: a picture is .jpg or .png", "fivemforge live shot --out look.png")
    return link.shot(folder, a.player, out, min(max(320, a.width), 3840), at=a.at, look=a.look, force=a.force)


def _live_orbit(link, folder, a, words) -> dict:
    center = _numbers(words) if words else None
    if center is not None and len(center) != 3:
        raise ForgeError("orbit takes x y z (or nothing for the player's position)", "fivemforge live orbit 215.8 -810.1 30.7 --out orbit_shots")
    out_dir = Path(a.out) if a.out else None
    width = min(max(320, a.width), 2560)
    return link.orbit(folder, a.player, center, out_dir, radius=a.radius, height=a.height, width=width, force=a.force)


def _live_pins(link, folder, a, words) -> dict:
    out_dir = Path(a.out) if a.out else None
    return link.pins(folder, clear=a.clear, out_dir=out_dir)


def _live_ui(link, a, words) -> dict:
    sub = words[0] if words else "list"
    code = " ".join(words[1:]) if sub == "eval" else ""
    out = Path(a.out) if a.out else None
    return link.ui(sub, page=a.page, code=code, port=a.port, out=out, seconds=a.seconds or 2.0, force=a.force)


def _live_attach(link, folder, a, words) -> dict:
    if a.clear:
        return link.attach(folder, clear=True, player=a.player)
    model = _one(words, "one prop model name", "fivemforge live attach prop_ld_flow_bottle --bone PH_R_Hand")
    pos = tuple(a.pos) if a.pos else (0.0, 0.0, 0.0)
    rot = tuple(a.rot) if a.rot else (0.0, 0.0, 0.0)
    out = Path(a.out) if a.out else None
    return link.attach(folder, model, bone=a.bone, pos=pos, rot=rot, player=a.player, out=out, width=min(max(320, a.width), 3840))


def _live_ped(link, folder, a, words) -> dict:
    if a.clear:
        return link.preview_ped(folder, clear=True, player=a.player)
    model = _one(words, "one ped model name", "fivemforge live ped s_m_y_cop_01 --scenario WORLD_HUMAN_COP_IDLES")
    out = Path(a.out) if a.out else None
    return link.preview_ped(
        folder, model, scenario=a.scenario, anim=a.anim, at=a.at,
        player=a.player, out=out, width=min(max(320, a.width), 3840),
    )


def _live_place(link, folder, a, words) -> dict:
    from ..server.placement import place
    return place(link, folder, a, words)


def _live_perf(link, folder, a, words) -> dict:
    from ..server import profile

    seconds = min(max(2, a.seconds or 10), 60)
    trace = link.record(folder, seconds, Path(a.out) if a.out else None, settings(folder)["edition"])
    out = {"server": profile.table(profile.read(trace), 10), "recording": str(trace)}
    if link.call(folder, "status")["players"]:
        out["client"] = link.call(folder, "frames", {"player": a.player, "seconds": 5}, timeout=60)
    out["next"] = f"fivemforge profile <later recording> --compare {quote(trace)}"
    return out


@command(
    "profile",
    "A FiveM profiler recording as a table: time per resource, event and thread, and what changed between two",
    "server",
    args=[
        arg("trace", metavar="trace.json", help="written by `profiler saveJSON` or `fivemforge live perf`"),
        arg("--compare", metavar="BEFORE", help="an earlier recording of the same scene"),
        arg("--resource", metavar="NAME", help="only the sections of this resource"),
        arg("--top", type=int, default=15, metavar="N", help="rows per table (default 15)"),
    ],
    examples=["fivemforge profile run.json", "fivemforge profile run.json --resource shop", "fivemforge profile after.json --compare before.json"],
    notes="A resource is charged for its own work, not for the exports of others it calls. "
    "On a server a tick has 50 ms; a client frame at 60 fps has 16.",
)
def profile_command(a) -> dict:
    from ..server import profile

    now, top = profile.read(Path(a.trace)), max(1, a.top)
    if a.compare:
        return profile.compare(profile.read(Path(a.compare)), now, top)
    return profile.table(now, top, a.resource)

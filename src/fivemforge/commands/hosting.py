"""host: a server that lies at a hoster. What goes up, what somebody changed there, and the way back."""
from __future__ import annotations

from pathlib import Path

from ..registry import arg, command
from ..util import ForgeError

ACTIONS = {
    "connect": "save the address of a server, once",
    "connections": "the saved servers",
    "disconnect": "forget one",
    "plan": "what would go up now, and whether the server has to stop for it",
    "push": "upload what is committed; --live: while the server runs",
    "sync": "what somebody changed on the server; --apply brings it into the project",
    "history": "every upload, newest first",
    "rollback": "put back what was there before the last upload, or before --to",
    "test": "rehearse the next upload on this PC; with ok or bad: what you saw in the game",
    "pack": "an archive of the changes for somebody who works without git",
    "mailbox": "ask a resource on the running server: status, console, lua, sql, reload",
}
ARGS = [
    arg("action", choices=list(ACTIONS), help="; ".join(f"{k}: {v}" for k, v in ACTIONS.items())),
    arg("words", nargs="*", metavar="server", help="the name of a saved connection or user@host (default: the active one); connect: the address; "
        "test: also ok or bad; mailbox: what to ask, for example `mailbox console`"),
    arg("--server", metavar="DIR", help="project folder (default: the current one)"),
    arg("--dry-run", action="store_true", help="push, rollback, sync, mailbox: only say what would happen; nothing is written, here or there"),
    arg("--live", action="store_true", help="push: over the mailbox while the server runs, then restart only what changed"),
    arg("--all", dest="all_files", action="store_true", help="sync: every file of the project; pack: the whole project"),
    arg("--apply", action="store_true", help="sync: write what the server has into the project; the files before are kept"),
    arg("--accept", action="append", default=[], metavar="FILE", help="sync: take the version of the server for this file"),
    arg("--keep", action="append", default=[], metavar="FILE", help="sync: keep your version of this file"),
    arg("--to", type=int, metavar="N", help="rollback: the state after upload N; 0 is before the first"),
    arg("--since", metavar="REF", help="push, sync, plan, pack, mailbox: compare with this git version instead of the last upload"),
    arg("--undo", action="store_true", help="push, mailbox: bring back what was before instead"),
    arg("--force", action="store_true", help="push, rollback, mailbox: also over files somebody changed on the server (they are kept in git); counts only for changes an answer has shown before; plan: --out into a folder with files; pack: files with a key in them, too"),
    arg("--leave-removed", action="store_true", help="push: leave files that were deleted here on the server"),
    arg("--test", dest="test_dir", metavar="DIR", help="push, sync, mailbox: a folder of this PC plays the server"),
    arg("--full", action="store_true", help="plan, push, sync, history, rollback, mailbox: every row"),
    arg("--out", metavar="PATH", help="pack: folder or .zip; plan: folder to put the files into, to upload them by hand; mailbox: picture"),
    arg("--base", metavar="DIR", help="connect, push, sync, rollback, plan, mailbox: the resources folder on the server (default: the saved one)"),
    arg("--info", metavar="URL", help="connect, push, sync, rollback, mailbox: http://<address>:30120/dynamic.json, to wait until the server stopped"),
    arg("--port", type=int, metavar="N", help="connect, push, sync, rollback, mailbox: SFTP port (22)"),
    arg("--name", metavar="TEXT", help="connect: the name to save it under"),
    arg("--user", metavar="NAME", help="connect: SFTP account (default: from the address, else of this PC)"),
    arg("--host", metavar="HOST", help="connect: server address, instead of the first word"),
    arg("--note", metavar="TEXT", help="connect: what this server is, or whose"),
    arg("--default", action="store_true", help="connect: use this one when no name is given"),
    arg("--panel", metavar="URL", help="connect: page of the server in the panel of the host (Pterodactyl, Pelican)"),
    arg("--panel-server", "--panel-id", dest="panel_server", metavar="ID", help="connect: short id of the server, when --panel has none"),
    arg("--panel-key", metavar="KEY", help="connect: Client API key; better --panel-key-prompt, which nobody sees"),
    arg("--panel-key-prompt", action="store_true", help="connect: ask for the key, hidden"),
    arg("--panel-key-env", metavar="VAR", help="connect: environment variable that holds the key"),
    arg("--panel-full-hours", type=float, metavar="H", help="connect, sync: read everything again after H hours (24; 0 never)"),
    arg("--no-activity", action="store_true", help="sync: read every file, do not ask the log of the panel"),
    arg("--include-untracked", action="store_true", help="sync: with --all, also files that are not in git"),
    arg("--bridge", metavar="PATH", help="push, plan, mailbox: the mailbox resource on the server (resources/[dev]/forge-mailbox)"),
    arg("--queue", metavar="DIR", help="push, mailbox: folder of a running `mailbox serve`, so that one sign-in is enough"),
    arg("--if-head", metavar="SHA", help="push, mailbox: only when the project is at this commit"),
    arg("--wait", type=float, metavar="S", help="push, mailbox: seconds to wait for the answer of the server"),
    arg("--code", metavar="TEXT", help="mailbox: Lua or SQL"),
    arg("--tail", type=int, metavar="N", help="mailbox: console lines (80)"),
    arg("--refresh", action="store_true", help="mailbox: reload: run refresh first"),
    arg("--replicated", action="store_true", help="mailbox: convar: tell the clients, too"),
    arg("--width", type=int, metavar="PX", help="mailbox: client-shot: width (1280)"),
]


@command(
    "host", "A server at a hoster: upload changes with a way back, see and merge what others changed there", "ship", args=ARGS,
    examples=[
        "fivemforge host connect user@host --base /resources",
        "fivemforge host sync --all",
        "fivemforge host push --dry-run",
        "fivemforge host push",
        "fivemforge host push --live",
        "fivemforge host rollback",
        "fivemforge host history",
        "fivemforge host test ok",
        "fivemforge host pack --out D:/for-my-friend",
    ],
    notes="The project is a git folder. The password is typed by you into the prompt of sftp; the forge never sees or saves it. An upload refuses files that "
    "somebody changed on the server, tries itself and its way back on a copy first, and keeps what it replaced.",
)
def host(a) -> dict:
    return globals()["_" + a.action](a)


def _folder(a) -> Path:
    return Path(a.server) if a.server else Path(".")


def _target(a, action: str) -> str:
    if len(a.words) > 1:
        raise ForgeError(f"one server, not {len(a.words)} words: {' '.join(a.words)}", f"fivemforge host {action} [name|user@host]", next="fivemforge host connections")
    return a.words[0] if a.words else ""


def _way(a) -> dict:
    return {"base": a.base or "", "info": a.info or "", "port": a.port}


def _connect(a) -> dict:
    from ..server import connecting

    if len(a.words) > 1:
        raise ForgeError(f"one address, not {len(a.words)} words: {' '.join(a.words)}", "fivemforge host connect user@host --base /resources")
    repo = _folder(a)
    if not repo.is_dir():
        raise ForgeError(f"no folder {repo}", "run it in the project folder, or name that with --server")
    return connecting.connect(
        repo, a.words[0] if a.words else "", user=a.user or "", host=a.host or "", name=a.name or "", default=a.default, note=a.note or "", panel=a.panel or "",
        panel_server=a.panel_server or "", panel_key=a.panel_key or "", panel_key_env=a.panel_key_env or "", panel_key_prompt=a.panel_key_prompt,
        panel_full_hours=a.panel_full_hours, **_way(a))


def _connections(a) -> dict:
    from ..server import connections

    if a.words:
        raise ForgeError("connections takes no names", "host connections lists them, host connect adds one, host disconnect <name> removes one")
    return connections.listing(_folder(a))


def _disconnect(a) -> dict:
    from ..server import connections

    if len(a.words) != 1:
        raise ForgeError("disconnect needs one saved connection name", "fivemforge host connections lists them", next="fivemforge host connections")
    return connections.disconnect(_folder(a), a.words[0])


def _plan(a) -> dict:
    from ..server import way

    return way.plan(_folder(a), _target(a, "plan"), since=a.since or "", base=a.base or "", bridge=a.bridge, out=a.out, force=a.force, full=a.full)


def _push(a) -> dict:
    from ..server import push

    target = _target(a, "push")
    if a.live:
        return _mailbox_push(a, target)
    if a.if_head or a.queue or a.bridge:
        raise ForgeError("--if-head, --queue and --bridge belong to an upload while the server runs", "add --live", next="fivemforge host push --live --dry-run")
    return push.push(_folder(a), target, since=a.since or "", undo=a.undo, force=a.force, test_dir=a.test_dir, dry_run=a.dry_run, full=a.full,
                     leave_removed=a.leave_removed, **_way(a))


def _sync(a) -> dict:
    from ..server import sync

    return sync.sync(_folder(a), _target(a, "sync"), since=a.since or "", all_files=a.all_files, apply=a.apply, dry_run=a.dry_run, test_dir=a.test_dir,
                     full=a.full, no_activity=a.no_activity, panel_full_hours=a.panel_full_hours, include_untracked=a.include_untracked, accept=a.accept,
                     keep=a.keep, **_way(a))


def _history(a) -> dict:
    from ..server import rollback

    return rollback.shown_history(_folder(a), _target(a, "history"), full=a.full)


def _rollback(a) -> dict:
    from ..server import rollback

    return rollback.rollback(_folder(a), _target(a, "rollback"), to=a.to, force=a.force, dry_run=a.dry_run, full=a.full, **_way(a))


def _test(a) -> dict:
    from ..server import rollback, way

    words = [w for w in a.words if w not in ("ok", "bad")]
    verdict = [w for w in a.words if w in ("ok", "bad")]
    if len(words) > 1 or len(verdict) > 1:
        raise ForgeError(f"not understood: {' '.join(a.words)}", "fivemforge host test [server] [ok|bad]", next="fivemforge host test")
    if verdict:
        return rollback.judge(_folder(a), verdict[0], words[0] if words else "")
    return way.rehearse(_folder(a), words[0] if words else "")


def _pack(a) -> dict:
    from ..server import updates

    return updates.pack(_folder(a), _target(a, "pack"), since=a.since or "", out=a.out, everything=a.all_files, force=a.force)


# ---- mailbox --------------------------------------------------------------------------------------------------------------


def _mailbox(a) -> dict:
    from ..server.mailops import OPERATIONS, ask

    if not a.words or a.words[0] not in OPERATIONS:
        raise ForgeError(f"mailbox needs one of {', '.join(OPERATIONS)}" + (f", not {a.words[0]!r}" if a.words else ""), "fivemforge host mailbox status",
                         next="fivemforge host mailbox status")
    return ask(a.words[0], a.words[1:], a)


def _mailbox_push(a, target: str) -> dict:
    from ..server.mailops import ask

    return ask("push", [target] if target else [], a)

"""What can be asked of the mailbox resource on a running server: the list for the help, and the way from the command to the session."""
from __future__ import annotations

from pathlib import Path

from ..util import ForgeError
from .mailqueue import CLIENT_OPS

# Purpose, positional arguments after the connection, and operation-specific flags.
OPERATIONS = {
    "init": ("Create the bridge resource in a server folder", "[SERVER]", "--out --force"),
    "serve": ("Hold one SFTP session for agents", "", "--server --queue"),
    "compare": ("Read remote bytes for a committed update without writing a request or reloading", "", "--server --since --undo --full"),
    "push": ("Verify committed changes, transfer pending files and reload the affected group", "",
             "--server --since --if-head --undo --dry-run --force --full"),
    "reload": ("Restart named resources and their dependents", "RESOURCE [RESOURCE ...]", "--server --refresh --force"),
    "status": ("Check occupancy, bridge and refresh readiness", "", ""),
    "players": ("List connected players", "", ""),
    "console": ("Read recent console messages", "", "--tail"),
    "convar": ("Read a setting, or change it when a value is supplied", "NAME [VALUE]", "--replicated"),
    "client-shot": ("Request a game screenshot from a staff client", "[PLAYER]", "--out --width --force"),
    "client-lua": ("Run a development check on a staff client", "[PLAYER]", "--code"),
    "lua": ("Run a development check on the server", "", "--code"),
    "sql": ("Read the server database", "", "--code"),
}
REQUIRED = {"serve": "--queue", "client-shot": "--out", "client-lua": "--code", "lua": "--code", "sql": "--code"}
EXAMPLES = {
    "init": ["myserver"],
    "serve": ["user@host --base /resources --server . --queue ../session"],
    "compare": ["--server . --since live --queue ../session", "user@host --base /resources --server . --since live"],
    "push": ["--server . --since live --base /resources --dry-run",
             "--queue ../session --server . --since <from_commit> --if-head <to_commit>"],
    "reload": ["shop --queue ../session --server ."],
}


def describe(operation: str | None, options: list[dict]) -> dict:
    menu = "host mailbox"
    if not operation:
        return {"command": menu, "action": "mailbox", "help": "Hosted server operations over SFTP",
                "operations": {k: v[0] for k, v in OPERATIONS.items()},
                "options": [o for o in options if o["name"] in {"--base", "--server", "--port", "--bridge", "--queue", "--test", "--wait"}],
                "examples": ["fivemforge host mailbox push " + EXAMPLES["push"][0]],
                "next": "fivemforge capabilities host mailbox compare"}
    if operation not in OPERATIONS:
        raise ForgeError(f"unknown mailbox operation {operation!r}", "choose from " + ", ".join(OPERATIONS),
                         next="fivemforge capabilities host mailbox")
    description, positional, extra = OPERATIONS[operation]
    flags = set(extra.split())
    connections = []
    if operation != "init":
        flags.update(("--base", "--bridge", "--port", "--test"))
        if operation != "serve":
            flags.add("--wait")
        connections.extend(["user@host --base /resources", "--test <rehearsal-folder> --base resources"])
        if operation in CLIENT_OPS:
            flags.add("--queue")
            connections.append("--queue <signed-in-session> (omit target and connection flags)")
        if operation == "push":
            connections.append("--base /resources --dry-run (local only)")
    fields = [{**o, **({"required": True} if o["name"] == REQUIRED.get(operation) else {})} for o in options if o["name"] in flags]
    prefix = f"{menu} {operation}"
    example = f"user@host {positional} --base /resources".replace("  ", " ")
    if operation in REQUIRED:
        example += f" {REQUIRED[operation]} <value>"
    return {"command": prefix, "action": "mailbox", "operation": operation, "help": description,
            "positional": positional, "connection_choices": connections, "options": fields,
            "examples": [f"fivemforge {prefix} {suffix}" for suffix in EXAMPLES.get(operation, [example])],
            "next": "fivemforge guide hosted-server#while-people-play"}

def _player(words: list[str]) -> int | None:
    return int(words[0]) if words and words[0].isdigit() else None


def _simple(op: str, words: list[str], a) -> dict | None:
    """The questions that are one request to the resource: their arguments, None when it is another kind."""
    if op in ("lua", "sql", "client-lua"):
        if not a.code:
            what, example = ("SELECT ...", "SELECT 1") if op == "sql" else ("<lua>", "return 1")
            raise ForgeError(f'mailbox {op} needs --code "{what}"', f'fivemforge host mailbox {op} --code "{example}"')
        return {"query": a.code} if op == "sql" else {"code": a.code} if op == "lua" else {"player": _player(words), "code": a.code}
    if op == "convar":
        if not words:
            raise ForgeError("mailbox convar needs <name> [value]", "fivemforge host mailbox convar shop_tax 7", next="fivemforge host mailbox status")
        return {"name": words[0], **({"value": " ".join(words[1:]), "replicated": bool(a.replicated)} if len(words) > 1 else {})}
    return {"status": {}, "players": {}, "console": {"tail": a.tail or 80}}.get(op)


def _through_the_queue(op: str, words: list[str], repo: Path, a) -> dict:
    from . import mailbox as mb
    from .mailqueue import submit

    if a.base or a.bridge or a.test_dir or a.port or (words and (op != "reload" or "@" in words[0])):
        raise ForgeError("the queue already has a target, port, base and bridge", "use those options on mailbox serve only")
    job: dict = {"op": op}
    if op in ("compare", "push"):
        if op == "push" and a.dry_run:
            return mb.push_live(repo, base="resources", since=a.since or "", undo=a.undo, dry_run=True, if_head=a.if_head, full=a.full)
        job.update(repo=str(repo.resolve()), since=a.since or "", undo=a.undo, full=a.full, force=a.force, if_head=a.if_head)
    elif op == "reload":
        job.update(args={"resources": words, "refresh": a.refresh}, force=a.force, **({"repo": str(repo.resolve())} if a.server else {}))
    return submit(a.queue, job, wait=a.wait if a.wait is not None else 180)


def _server_and_rest(op: str, words: list[str], repo: Path, a) -> tuple[str, list[str]]:
    """`shop` behind reload may be a resource, or the name of a saved server."""
    from . import connections

    if not words:
        return "", []
    named = "@" in words[0] or words[0] in connections.read(repo)["connections"]
    takes_words = op in ("reload", "convar", "client-shot", "client-lua")
    return (words[0], words[1:]) if named or not takes_words else ("", words)


def ask(op: str, words: list[str], a) -> dict:
    """One question to the mailbox. `words`: the server, then what the question needs; `a`: the options of the command."""
    from . import connections
    from . import mailbox as mb

    if a.if_head and op != "push":
        raise ForgeError("--if-head is for an upload", "compare first and pass the resulting to_commit to push --live")
    if a.dry_run and op != "push":
        raise ForgeError("--dry-run is only for an upload", "`mailbox compare` compares and writes nothing", next="fivemforge host mailbox compare")
    repo = Path(a.server) if a.server else Path(".")
    if a.queue and op != "serve":
        return _through_the_queue(op, words, repo, a)
    if op == "init":
        if len(words) > 1 or words and a.out:
            raise ForgeError("mailbox init takes one folder", "quote a path with spaces", next="fivemforge host mailbox init <server folder>")
        return mb.init_resource(words[0] if words else a.out or a.server or ".", force=a.force)
    target, words = _server_and_rest(op, words, repo, a)
    if op in ("push", "compare") and words:
        raise ForgeError(f"unexpected arguments: {' '.join(words)}", "give the project with --server and the git version with --since")
    offline = op == "push" and a.dry_run
    cfg = connections.resolve(repo, target, base=a.base or "", info=a.info or "", port=a.port, allow_missing=bool(a.test_dir or offline))
    way = {"base": cfg["base"] or "/resources", "bridge": a.bridge, "port": cfg["port"], "test_dir": a.test_dir, "connection": cfg["name"]}
    if op == "push":
        return mb.push_live(repo, cfg["target"], since=a.since or "", undo=a.undo, force=a.force, dry_run=a.dry_run, if_head=a.if_head,
                            timeout=float(a.wait or 45), full=a.full, **way)
    if op == "serve" and not a.queue:
        raise ForgeError("mailbox serve needs --queue <folder>", "fivemforge host mailbox serve --queue queue")
    if op == "client-shot" and not a.out:
        raise ForgeError("mailbox client-shot needs --out <picture.jpg|png>", "fivemforge host mailbox client-shot 1 --out shot.jpg")
    payload = _simple(op, words, a)
    with mb.MailboxSession(cfg["target"], repo=repo, **way) as mbox:
        if not a.test_dir and cfg["source"] == "address":
            connections.remember(repo, cfg)
        if payload is not None:
            return mbox.call(op.replace("-", "_"), payload, float(a.wait or 30))
        if op == "serve":
            return mbox.serve_queue(a.queue, repo_dir=a.server)
        if op == "compare":
            return mbox.compare(repo, since=a.since or "", undo=a.undo, full=a.full)
        if op == "reload":
            return mbox.reload_resources(words, repo_dir=a.server, refresh=bool(a.refresh), force=bool(a.force), timeout=float(a.wait or 45))
        return mbox.client_shot(_player(words), a.out, width=a.width or 1280, force=bool(a.force), timeout=float(a.wait or 30))

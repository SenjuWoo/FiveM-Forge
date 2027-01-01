"""Before an upload: what would go, whether the server has to stop for it, and a rehearsal on this PC."""
from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from ..util import ForgeError, clip, read_text, shell_word, write_text
from . import changes, deploys, hosted, push, quote
from .mailbox import DEFAULT_NAME, live_rules


def plan(repo_dir, target: str = "", *, since: str = "", base: str = "", bridge: str | None = None, out: str | None = None, force: bool = False,
         full: bool = False) -> dict:
    """What an upload would do, and which of the two ways it can take. Reads the project only."""
    at = hosted.place(repo_dir, target, base=base, only_name=True)
    repo = at.repo
    settled = "" if since else deploys.settle(repo, at.name, act=False)
    ref = since if since == "working" else settled or deploys.since_for(repo, at.name, since)
    ch = changes.read(repo, ref)
    if since == "working" and not (ch.files or ch.deleted):
        return {"ok": True, "since": "working", "files": 0, "note": "nothing is changed that is not committed", "next": at.command("plan")}
    rules = live_rules(ch, bridge=(bridge or "").rstrip("/").rsplit("/", 1)[-1] or DEFAULT_NAME)
    why = list(rules["blockers"])
    if ch.deleted:
        why = [w for w in why if "deleted" not in w] + [f"{len(ch.deleted)} files go: only an upload to a stopped server puts them aside"]
    names = lambda rows: rows if full else clip(rows, 10)["items"]  # noqa: E731
    doc = {"ok": True, "since": since or deploys.bookmark(repo, at.name), **at.said, "files": len(ch.files), "removes": len(ch.deleted),
           "resources": rules["targets"], "changed": names(ch.files), **({"new": names(sorted(ch.new))} if ch.new else {}), **({"removed": names(ch.deleted)} if ch.deleted else {}),
           **({"not_for_the_server": names(ch.others)} if ch.others else {}), **({"never_sent": names(ch.blocked)} if ch.blocked else {}),
           **({"not_committed": names(ch.uncommitted)} if ch.uncommitted else {})}
    shown = [k for k, rows in (("changed", ch.files), ("removed", ch.deleted), ("not_committed", ch.uncommitted)) if k in doc and len(doc[k]) < len(rows)]
    if shown:
        doc["not_shown"] = f"more of {', '.join(shown)}: --full"
    if not ch.files and not ch.deleted:
        note = "nothing to upload: " + (f"{len(ch.uncommitted)} changed files are not committed yet" if ch.uncommitted else "the server has this version")
        return {**doc, "note": note, "next": 'git add <files> && git commit -m "<what changed>"' if ch.uncommitted else at.command("sync --all")}
    if since == "working":
        return {**doc, "note": "an upload sends what is committed", "next": 'git add <files> && git commit -m "<what changed>"'}
    if out:
        doc["staged_to"] = _stage(ch, Path(out).resolve(), force)
        doc["note"] = "upload the content of this folder into the project folder of the server"
    way = "stopped" if why else "live"
    again = f" --since {shell_word(since)}" if since else ""
    if way == "live":
        steps = ["this can go up while the server runs, when the mailbox resource is on it (`fivemforge guide hosted-server`): "
                 + at.command("push --live" + again), "or with the server stopped: " + at.command("push" + again)]
        if rules["empty"]:
            steps.insert(0, "wait until nobody is online: the resource list has to be read again")
    else:
        steps = ["stop the server in the panel of the host", at.command("push" + again), "start the server"]
    tested = _tested(repo, ref)
    if any(r["level"] != "none" for r in tested.values()) or not tested or ch.deleted or any(f.endswith(".cfg") for f in ch.others):
        steps.append("try it in the game, then: " + at.command("test ok") + ", or " + at.command("rollback"))
    if first := [n for n, r in tested.items() if not r["proven"]]:
        steps.insert(0, f"not proven yet: {', '.join(first[:5])}{' ..' if len(first) > 5 else ''}. `fivemforge preflight` says which test they need, on this PC")
        tested = {n: tested[n] for n in names(first)}
    return {**doc, "way": way, **({"why": why} if why else {}), **({"restarts": rules["targets"] + rules["deps"]} if way == "live" else {}), **({"tested": tested} if first else {}),
            "steps": steps, "next": "fivemforge preflight" + ("" if repo == Path.cwd() else f" --server {quote(repo)}") if first else at.command("test")}


def _tested(repo: Path, since: str) -> dict:
    """What `preflight` knows about the resources of this upload. It informs; a project it cannot read goes up all the same."""
    from ..preflight import steps

    try:
        return steps.states(repo, since)
    except (ForgeError, OSError):
        return {}


def rehearse(repo_dir, target: str = "") -> dict:
    """Play the next upload and its way back on a copy of the files the server should hold. No sign-in, nothing leaves this PC."""
    at = hosted.place(repo_dir, target, only_name=True)
    repo = at.repo
    ref = deploys.settle(repo, at.name, act=False) or deploys.since_for(repo, at.name)
    ch = changes.read(repo, ref)
    if not ch.files and not ch.deleted:
        return {"ok": True, "note": "nothing to rehearse: the server has this version", "next": at.command("plan")}
    held = [n for n in (*ch.files, *ch.deleted) if n not in ch.new]
    box = Path(tempfile.mkdtemp(prefix="forge-host-test-"))
    try:
        (box / "resources").mkdir()
        for n, data in changes.blobs(repo, ch.base_commit, held).items():
            f = box / "resources" / n.removeprefix(ch.root)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
        got = push.push(repo, at.cfg["name"], base="resources", test_dir=str(box), since=ref)
    except OSError as e:
        raise ForgeError(f"the copy could not be made: {e}", "check the free space on the drive of the temporary files") from e
    finally:
        shutil.rmtree(box, ignore_errors=True)
    if not got["ok"]:
        return {**got, "next": at.command("plan")}
    way_back = got.get("rehearsal", {})
    return {"ok": True, "rehearsed": len(ch.files) + len(ch.deleted), "resources": ch.resources(), "way_back": "works" if way_back.get("ok") else way_back.get("why"),
            "checked": "every file arrives as it is committed, and the state before comes back byte for byte; on a copy on this PC, with the real transfer program",
            "not_checked": "what lies on the server now (`host push` looks before it writes), and whether the scripts work: fivemforge check, fivemforge test",
            "next": at.command("push")}


def _stage(ch: changes.Changes, out: Path, force: bool) -> str:
    """The files of an upload in a folder, for a host that only has a page to upload to."""
    if out == ch.repo or out in ch.repo.parents:
        raise ForgeError("--out must not hold the project", "use an empty folder")
    _empty_stage(out, force)
    for i in range(0, len(ch.files), 200):
        for name, data in changes.blobs(ch.repo, ch.head_commit, ch.files[i:i + 200]).items():
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            (out / name).write_bytes(data)
    write_text(out / "DEPLOY.json", json.dumps({"since": ch.since, "resources": ch.resources(), "files": ch.files, "removed": ch.deleted}, indent=2) + "\n")
    return str(out)


def _empty_stage(out: Path, force: bool) -> None:
    """Files of an earlier plan would be uploaded with the new ones. Only what that plan wrote is removed."""
    if not out.exists():
        return
    if not out.is_dir():
        raise ForgeError(f"{out} is a file", "--out takes a folder")
    try:
        plan = json.loads(read_text(out / "DEPLOY.json"))
        old = [x for x in (plan.get("files") or plan["safe_files"]) if isinstance(x, str)] + ["DEPLOY.json"]
    except (OSError, ValueError, KeyError, TypeError):
        old = []
    for rel in old:
        p = (out / rel).resolve()
        if out in p.parents and p.is_file():
            p.unlink()
            for d in p.parents:
                if d == out or any(d.iterdir()):
                    break
                d.rmdir()
    if any(out.iterdir()) and not force:
        raise ForgeError(f"{out} holds files that no plan put there", "use an empty folder, or --force to add to it")

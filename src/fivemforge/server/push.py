"""Upload what changed in the project since the last upload, over SFTP, in one sign-in.

Order:
  1. What lies between the bookmark of the server (deploys.py) and HEAD, inside resources; `server_owned` files stay out.
  2. Wait until `--info` (/dynamic.json) stops answering, if given.
  3. Read every file that would be written or go, also the new ones. Is one neither the old nor the new version, somebody changed it there:
     nothing is written.
  4. Do the whole upload and take it back again, on a copy of these files on this PC.
  5. Keep the old files in git, then write, put removed files into a folder beside the resources, read all back, compare the bytes.
  6. Write down what happened and move the bookmark.
"""
from __future__ import annotations

import hashlib
import json
import re

from ..util import ForgeError, clip, save_json
from . import changes, deploys, hosted, others, rollback, state_dir, transfer, trial

MANIFEST_FORMAT = "fivemforge-push-manifest/1"


def batch_manifest(root: str, entries: list[tuple[str, str, bytes]]) -> dict:
    """One manifest for a whole multi-file push: target root, paths, sizes and sha256 per file.

    `entries` is [(repo path, remote path, bytes)]. The digest covers the full sorted batch, also when an answer shows a part of it.
    """
    files = [{"path": path, "remote": far, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
             for path, far, data in sorted(entries, key=lambda item: item[1])]
    total = sum(row["size"] for row in files)
    canonical = {"format": MANIFEST_FORMAT, "target_root": root, "files": [[row["path"], row["remote"], row["size"], row["sha256"]] for row in files]}
    digest = hashlib.sha256(json.dumps(canonical, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"format": MANIFEST_FORMAT, "id": digest[:16], "sha256": digest, "root": root, "target_root": root,
            "count": len(files), "total_bytes": total, "paths": [row["path"] for row in files], "files": files,
            "summary": f"{len(files)} file(s), {total} bytes -> {root} (manifest {digest[:16]})"}


def shown_manifest(manifest: dict, full: bool) -> dict:
    """The paths stand in the plan already; without --full the manifest is its number, its sizes and its fingerprint."""
    return manifest if full else {k: manifest[k] for k in ("id", "sha256", "count", "total_bytes")}


def odd_names(names: list[str]) -> list[str]:
    return [n for n in names if re.search(r'["\\\x00-\x1f]', n)]


def _shown(plan: dict, ch: changes.Changes, full: bool) -> dict:
    """At most ten paths of a kind, with their number. The same path is printed once."""
    rows = {"files": plan["files"], "new_files": plan["new"], "removes": plan["removes"], "blocked_server_owned": ch.blocked,
            "not_for_the_server": ch.others, "not_committed": ch.uncommitted}
    out, cut = {}, []
    for k, v in rows.items():
        if v or k == "files":
            out[k] = v if full else clip(v, 10)["items"]
            if len(out[k]) < len(v):
                cut.append(f"{len(v) - len(out[k])} of {k}")
    return {**out, **({"not_shown": f"{', '.join(cut)}: --full"} if cut else {})}


def push(repo_dir, target: str = "", *, base: str = "", info: str = "", port: int | None = None, since: str = "", undo: bool = False,
         force: bool = False, test_dir: str | None = None, dry_run: bool = False, full: bool = False, leave_removed: bool = False) -> dict:
    """Upload the difference between the bookmark (or `since`) and HEAD, or with `undo` bring back what was before.

    `target` may be a saved connection, the active connection (empty), or user@host, which is saved after the first sign-in.
    """
    if since == "working":
        raise ForgeError("an upload sends what is committed", "commit first, then run it without --since")
    at = hosted.place(repo_dir, target, base=base, info=info, port=port, test_dir=test_dir, without_address=dry_run)
    repo = at.repo
    trial.need_none(repo, at.name, test_dir)
    if undo and not test_dir and deploys.history(repo, at.name) and since in ("", "live"):
        return rollback.rollback(repo_dir, target, base=base, info=info, port=port, force=force, dry_run=dry_run, full=full)
    settled = "" if since or test_dir else deploys.settle(repo, at.name, act=not dry_run)
    ref = settled or deploys.since_for(repo, at.name, since)
    ch = changes.read(repo, ref)
    plan, job = _plan(at, ch, undo, leave_removed)
    manifest = batch_manifest(at.base, [(n, job.far[n], data) for n, data in job.want.items() if data is not None])
    out = {"ok": True, "mode": "undo" if undo else "upload", "since": deploys.bookmark(repo, at.name) if settled else ref, **at.said, "to": at.base,
           **_shown(plan, ch, full), "resources": clip(plan["resources"], len(plan["resources"]) if full else 20)["items"],
           "total": len(plan["files"]), "manifest": shown_manifest(manifest, full)}
    if plan["stays"]:
        out["stays_on_the_server"] = plan["stays"] if full else clip(plan["stays"], 10)["items"]
    if not job.want:
        return {**out, "note": "nothing to upload: the server has this version", "next": at.command("sync --all")}
    if dry_run:
        return {**out, "dry_run": True, "checked": "the commits here; the server was not asked. The upload itself looks there first and stops when somebody else changed something", "next": at.command("push")}
    if at.cfg["info"] and not test_dir:
        hosted.wait_for_stop(at.cfg["info"])
    with at.open() as remote:
        return _send(at, ch, job, out, plan, remote, force=force, manifest=manifest, full=full, undo=undo)


def _plan(at: hosted.Place, ch: changes.Changes, undo: bool, leave_removed: bool) -> tuple[dict, transfer.Job]:
    gone = [] if leave_removed else ch.deleted
    odd = odd_names([*ch.files, *gone])
    if odd:
        raise ForgeError(f"{len(odd)} file names hold quotes, backslashes or line breaks, which SFTP cannot send",
                         f"rename them and commit: {', '.join(odd[:10])}")
    new = changes.blobs(at.repo, ch.head_commit, ch.files)
    old = changes.blobs(at.repo, ch.base_commit, [*(n for n in ch.files if n not in ch.new), *gone])
    names = [*ch.files, *gone]
    want = {n: (old if undo else new).get(n) for n in names}
    aside = ""
    if any(data is None for data in want.values()):
        aside = transfer.aside_folder(at.base, 0 if at.test_dir else deploys.next_number(at.repo))
    job = transfer.Job(at.base, {n: at.far(n, ch.root) for n in names}, {n: [old.get(n), new.get(n)] for n in names}, want, aside)
    return {"files": [n for n in names if want[n] is not None], "new": sorted(n for n in names if want[n] is not None and (new if undo else old).get(n) is None),
            "removes": sorted(n for n in names if want[n] is None), "stays": list(ch.deleted) if leave_removed else [],
            "resources": sorted({ch.resource[n] for n in names})}, job


def _stops(at: hosted.Place, against: dict, there: dict, near: others.Beside, force: bool) -> dict:
    """{} when this may go up."""
    if "sftp_said" in against or not (against or near.there):
        return refusal(at, against) if against else {}
    changed = {n: there[n] for k in ("foreign_changes", "not_on_the_server") for n in against.get(k, ())} | near.there
    counts, said = others.may_force(at.repo, at.name or str(at.test_dir), changed, force)
    if counts:
        return {}
    return {**refusal(at, {**against, **({"beside_yours": sorted(near.there)} if near.there else {})}), **said}


def refusal(at: hosted.Place, against: dict) -> dict:
    """What stands against writing, and what to do about each."""
    foreign, missing = against.get("foreign_changes"), against.get("not_on_the_server")
    out = {k: clip(v, 30)["items"] for k, v in against.items()}
    if foreign:
        return {"error": "NOTHING UPLOADED: files on the server were changed there", **out,
                "fix": "bring those changes into the project first: `host sync` shows them, with --apply it writes them here",
                "next": at.command("sync --all --apply" if "beside_yours" in against else "sync --apply")}
    if missing:
        return {"error": "NOTHING UPLOADED: files that should be on the server are not there", **out,
                "fix": "is --base the resources folder of this server? If somebody deleted them there: `host sync` names them. --force uploads them anyway",
                "next": at.command("sync")}
    if against.get("beside_yours"):
        return {"error": f"NOTHING UPLOADED: {others.BESIDE}", **out, "fix": others.TAKE_IN, "next": at.command("sync --all --apply")}
    return {"error": "NOTHING UPLOADED: the server could not be read", **out, "fix": "check --base and the rights of this account"}


def _send(at, ch, job, out, plan, remote, *, force, manifest, full, undo) -> dict:
    out.update(at.said)
    there, against = transfer.inspect(remote, job)
    near = others.Beside() if undo else others.beside(at.repo, ch, lambda n: at.far(n, ch.root), remote.fetch)
    if stop := _stops(at, against, there, near, force):
        return {**out, "ok": False, "uploaded": 0, **stop, "exit": 1}
    if not (undo or against or near.there):
        out.update(near.said(len(job.far)))
    rehearsed = transfer.rehearse(job, there)
    if rehearsed.get("ok") is False:
        return {**out, "ok": False, "uploaded": 0, "error": "NOTHING UPLOADED: the rehearsal on a copy did not give the files as wanted, there and back",
                "rehearsal": rehearsed, "fix": "a file name this system cannot hold, for example; rename the files under `differs`", "exit": 1}
    if late := others.late(job, there, remote.fetch):
        return {**out, "ok": False, "uploaded": 0, "error": "NOTHING UPLOADED: somebody wrote to the server while this upload was being prepared", "changed_just_now": late[:30],
                "fix": "somebody else is working on it right now: talk to each other, then run it again", "next": at.command("sync --all"), "exit": 1}
    before = "" if at.test_dir else deploys.keep(at.repo, at.name, ch.base_commit, there, f"The server before an upload to {at.name}\n")
    try:
        wrong = transfer.carry_out(remote, job, there)
        broke = ""
    except transfer.Untouched:
        raise
    except ForgeError as e:
        wrong, broke = list(job.far), str(e)
    right = len(job.far) - len(wrong)
    out.update(ok=not wrong, uploaded=right, verified=f"{right} of {len(job.far)} files match", rehearsal=rehearsed)
    if job.moved and not undo:
        out["removed_files_lie_in"] = job.aside
    if before:
        _note(at, ch, job, plan, out, before, bool(wrong), manifest, undo)
    if wrong:
        said = [x for x in remote.run.said if x][-5:]
        return {**out, "mismatched": clip(wrong, 30)["items"], **({"error": broke} if broke else {}), **({"sftp_said": said} if said else {}), "exit": 1,
                "fix": "the server holds old and new files now: run the same command again, or go back with `host rollback`; keep it stopped until then",
                "next": at.command("push")}
    if at.test_dir:
        return {**out, "note": "a rehearsal: no server was touched, nothing was written down", "next": "fivemforge host push"}
    if not at.cfg["info"]:
        out["not_checked"] = "whether the server was stopped: save its address with `host connect ... --info http://<address>:30120/dynamic.json`, then an upload waits for it"
    return {**out, "next": "start the server and try it, then: " + at.command("test ok"), "way_back": at.command("rollback")}


def _note(at, ch, job, plan, out, before, unfinished: bool, manifest: dict, undo: bool) -> None:
    """The record, the bookmark, and the whole list as a file."""
    after = ch.base_commit if undo else ch.head_commit
    record = deploys.write(at.repo, deploys.Record(
        0, at.name, before, after, kind="rollback" if undo else "push", state="unfinished" if unfinished else "untested", files=list(job.far),
        new=plan["new"], removed=plan["removes"], resources=plan["resources"], bookmark=deploys.bookmark(at.repo, at.name), root=ch.root, aside=job.aside))
    folder = state_dir(at.repo) / "deployments"
    folder.mkdir(exist_ok=True)
    save_json(folder / f"{record.n}.json", manifest, indent=1)
    out["deployment"] = record.n
    if unfinished:
        return
    moved = deploys.move(at.repo, at.name, ch.base_commit, after)
    if moved:
        out["bookmark"] = f"tag {moved} now names what lies on the server"
    else:
        out["bookmark"] = f"tag {record.bookmark} stayed where it is: this upload began at a later version than the one it names"

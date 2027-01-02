"""The way back: put the server into the state it had before an upload, and the list of what was uploaded.

Every upload kept the files it replaced (deploys.py). A rollback takes the files that were touched since, checks that nobody changed them on
the server in the meantime, rehearses on a copy like an upload, writes the old bytes, and puts files that were new into the folder for removed
ones. It is written down as an upload of its own, so it can be taken back too.
"""
from __future__ import annotations

from ..util import ForgeError, clip
from . import changes, deploys, hosted, others, transfer, trial


def rollback(repo_dir, target: str = "", *, to: int | None = None, base: str = "", info: str = "", port: int | None = None, force: bool = False,
             dry_run: bool = False, full: bool = False) -> dict:
    at = hosted.place(repo_dir, target, base=base, info=info, port=port, without_address=dry_run)
    repo = at.repo
    trial.need_none(repo, at.name)
    past = deploys.history(repo, at.name)
    if not past:
        raise ForgeError(f"no upload to {at.name or 'this server'} was written down, so there is nothing to take back",
                         "the forge writes them down since version 2; for an older one: fivemforge host push --since <old version> --undo",
                         next=at.command("history"))
    if to is None:
        undone = past[:1]
    else:
        if to and to not in {r.n for r in past}:
            raise ForgeError(f"no upload {to} to {at.name}", "numbers: " + ", ".join(str(r.n) for r in past[:12]) + "; 0 is the state before the first",
                             next=at.command("history"))
        undone = [r for r in past if r.n > to]
    if not undone:
        raise ForgeError(f"{to} is the last upload: the server is in that state", "name an earlier number", next=at.command("history"))
    job, plan = _job(at, undone)
    shown = {k: v if full else clip(v, 10)["items"] for k, v in plan.items() if v}
    out = {"ok": True, "mode": "rollback", **at.said, "takes_back": [r.n for r in undone], "total": len(job.far), **shown}
    if dry_run:
        return {**out, "dry_run": True, "next": at.command("rollback" + (f" --to {to}" if to is not None else ""))}
    if at.cfg["info"]:
        hosted.wait_for_stop(at.cfg["info"])
    with at.open() as remote:
        there, against = transfer.inspect(remote, job)
        foreign = [n for k in ("foreign_changes", "not_on_the_server") for n in against.get(k, ())]
        counts, said = others.may_force(repo, at.name, {n: there[n] for n in foreign}, force) if foreign else (force, {})
        if against and (not counts or "sftp_said" in against):
            return {**out, "ok": False, "error": "NOTHING CHANGED: files were changed on the server since that upload", "changed_there": clip(foreign, 30)["items"],
                    **({"sftp_said": against["sftp_said"]} if "sftp_said" in against else {}),
                    "fix": "look at them with `host sync`; --force writes the old files over them, and what lies there now is kept in git", **said,
                    "next": at.command("sync"), "exit": 1}
        rehearsed = transfer.rehearse(job, there)
        if rehearsed.get("ok") is False:
            return {**out, "ok": False, "error": "NOTHING CHANGED: the rehearsal on a copy failed", "rehearsal": rehearsed, "exit": 1}
        before = deploys.keep(repo, at.name, undone[0].after, there, f"The server before a rollback of {at.name}\n")
        wrong = transfer.carry_out(remote, job, there)
    after = undone[-1].before
    names = list(job.far)
    record = deploys.write(repo, deploys.Record(
        0, at.name, before, after, kind="rollback", state="unfinished" if wrong else "untested", files=names,
        new=[n for n in names if there[n] is None and job.want[n] is not None], removed=[n for n in names if job.want[n] is None],
        resources=sorted({x for r in undone for x in r.resources}), bookmark=undone[0].bookmark, root=undone[0].root, aside=job.aside,
        note="took back " + ", ".join(str(r.n) for r in reversed(undone))))
    out.update(deployment=record.n, restored=len(names) - len(wrong), rehearsal=rehearsed)
    if wrong:
        return {**out, "ok": False, "mismatched": clip(wrong, 30)["items"], "exit": 1, "fix": "run the same command again; keep the server stopped until then",
                "next": at.command(f"rollback --to {undone[-1].n - 1} --force")}
    changes.git(repo, "tag", "-f", record.bookmark, after)
    return {**out, "note": "the project here still holds what was taken back, and the next upload would send it again: repair it, or undo the commit with git revert",
            "next": "start the server and try it, then: " + at.command("test ok")}


def _job(at: hosted.Place, undone: list[deploys.Record]) -> tuple[transfer.Job, dict]:
    """From the state after the newest of these uploads to the state before the oldest."""
    repo, start, goal = at.repo, undone[0].after, undone[-1].before
    names = list(dict.fromkeys(n for r in undone for n in r.files))

    def content(commit: str) -> dict[str, bytes]:
        held = set(changes._names(changes.git(repo, "ls-tree", "-r", "-z", "--name-only", commit)))
        return changes.blobs(repo, commit, [n for n in names if n in held])

    now, then = content(start), content(goal)
    # an upload that broke off left some files old and some new: both are ours
    halfway = [content(r.before) for r in undone if r.state == "unfinished"]
    want = {n: then.get(n) for n in names}
    aside = transfer.aside_folder(at.base, deploys.next_number(repo)) if None in want.values() else ""
    job = transfer.Job(at.base, {n: at.far(n, undone[0].root) for n in names}, {n: [now.get(n), *(h.get(n) for h in halfway)] for n in names}, want, aside)
    return job, {"files": [n for n in names if want[n] is not None], "removes": [n for n in names if want[n] is None]}


def shown_history(repo_dir, target: str = "", *, full: bool = False) -> dict:
    at = hosted.place(repo_dir, target, only_name=True)
    every = deploys.history(at.repo)
    mine = [r for r in every if r.connection == at.name] if at.name else every
    rows = []
    for r in mine if full else mine[:12]:
        row = r.shown()
        said = changes.git(at.repo, "log", "-3", "--format=%s", f"{r.before}..{r.after}").decode("utf-8", "replace").splitlines() if r.kind != "rollback" else []
        rows.append({**row, **({"commits": said} if said else {}), **({"paths": r.files} if full else {})})
    out: dict = {"ok": True, **({"connection": at.name} if at.name else {}), "uploads": rows, "total": len(mine)}
    others = sorted({r.connection for r in every} - {at.name}) if at.name else []
    if others:
        out["other_servers"] = others
    if len(rows) < len(mine):
        out["not_shown"] = f"{len(mine) - len(rows)} older ones: --full"
    if not rows:
        return {**out, "note": "nothing was uploaded with the forge yet", "next": "fivemforge host plan"}
    bad = next((r for r in mine if r.state in ("bad", "unfinished")), None)
    return {**out, "next": "fivemforge host rollback" if bad and bad is mine[0] else "fivemforge host test ok" if mine[0].state == "untested" else "fivemforge host plan"}


def judge(repo_dir, verdict: str, target: str = "", *, number: int | None = None) -> dict:
    """What a person saw in the game, written to the upload it belongs to."""
    at = hosted.place(repo_dir, target, only_name=True)
    past = deploys.history(at.repo, at.name or None)
    record = next((r for r in past if number in (None, r.n)), None)
    if not record:
        raise ForgeError("no such upload" if number else "nothing was uploaded with the forge yet", "fivemforge host history lists them. A test on this PC before the first upload is noted by `fivemforge preflight`",
                         next="fivemforge host history" if number else "fivemforge preflight")
    record.state = verdict
    deploys.write(at.repo, record, again=True)
    from ..preflight import tidy

    left = tidy.holds(at.repo) if verdict != "bad" else []
    return {"ok": True, "upload": record.shown(), **({"still_on_the_test_server": left} if left else {}),
            "next": "fivemforge host rollback" if verdict == "bad" else "fivemforge preflight done" if left else "fivemforge host pack"}

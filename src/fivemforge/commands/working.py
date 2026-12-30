"""next: where the work stands and the one command to run now."""
from __future__ import annotations

from pathlib import Path

from ..registry import arg, command
from ..util import ForgeError, shell_word

BEGIN = 'fivemforge plan "<what you want>" --start .'


@command("next", "Where am I, what now: what is made, what is checked, and the one command to run", "start",
         args=[arg("folder", nargs="?", default=".", help="the folder of the job, or a resource (default: here)"),
               arg("--done", action="store_true", help="the step that is open now is done: one you did by hand"),
               arg("--skip", action="store_true", help="leave the open step out"),
               arg("--finish", action="store_true", help="the job is finished: a person saw it in the game"),
               arg("--job", type=int, metavar="N", help="go on with this one of several jobs"),
               arg("--note", metavar="TEXT", help="something the next one has to know, kept in the job"),
               arg("--all", action="store_true", help="every job of the folder")],
         examples=["fivemforge next", "fivemforge next --done", "fivemforge next --job 2", 'fivemforge next --note "the owner wants blue vans"'],
         notes='A job begins with `fivemforge plan "<what you want>" --start <folder>`. Commands that run in the folder tick their steps by themselves.')
def next_(a) -> dict:
    from ..work import job
    folder = Path(a.folder)
    if not folder.exists():
        raise ForgeError(f"no such folder: {a.folder}", "give the folder the job was started in, or run it there", next="fivemforge next")
    file = job.find(folder)
    if not file:
        return _without(folder, bool(a.done or a.skip or a.finish or a.job or a.note))
    jobs = job.load(file)
    j = job.current(jobs, a.job)
    changed = _change(a, jobs, j)
    if changed:
        job.save(file, jobs)
        j = job.current(jobs)
    if a.all:
        return {"file": file.as_posix(), "jobs": [_line(x) for x in jobs["jobs"]], "next": "fivemforge next --job <number>"}
    return {**({"changed": changed} if changed else {}), **_where(file, jobs, j)}


def _change(a, jobs: dict, j: dict) -> str:
    """What the options change in the job, in words; empty for a plain question."""
    from ..work import job
    said = []
    if a.job:
        jobs["current"] = j["id"]
        said.append(f"job {j['id']} is the current one")
    if a.note:
        j["notes"].append(f"{job.now()} {a.note}")
        said.append("the note is kept")
    if a.done or a.skip:
        n, s = job.step(j)
        if not n:
            raise ForgeError("no step is open", "`fivemforge next --finish` ends the job once it was seen in the game", next="fivemforge next")
        s |= {"state": "left out" if a.skip else "done", "when": job.now()}
        said.append(f"step {n} is {s['state']}")
    if a.finish:
        j["finished"] = job.now()
        rest = next((x["id"] for x in jobs["jobs"] if not x.get("finished")), None)
        jobs["current"] = rest or j["id"]
        said.append(f"job {j['id']} is finished" + (f"; job {rest} comes next" if rest else ""))
    return "; ".join(said)


def _line(j: dict) -> str:
    from ..work import job
    n = job.step(j)[0]
    where = f"finished {j['finished']}" if j.get("finished") else f"at step {n} of {len(j['steps'])}" if n else "all steps done, to be seen in the game"
    return f"{j['id']}: {j['wish']} ({where})"


def _where(file: Path, jobs: dict, j: dict) -> dict:
    from ..work import job
    n, s = job.step(j)
    steps = job.listing(j)
    out = {"job": j["id"], "wish": j["wish"], "title": j["title"], "begun": j["begun"], "done": [x for i, x in enumerate(steps) if j["steps"][i].get("state")]}
    if j["notes"]:
        out["notes"] = j["notes"]
    folder, again = Path(j["at"]) if j.get("at") else None, ""
    if folder and folder.is_dir():
        more, again = _resource(file, jobs, folder)
        out |= more
    if j.get("finished"):
        out |= {"finished": j["finished"], "next": BEGIN}
    elif again:
        out |= {"now": f"`{again}` failed, or the files changed since: repair, then run it again", "next": f"fivemforge {again} {shell_word(job.place(j['at']))}"}
    elif n:
        out |= _open(j, n, s, steps)
    else:
        out |= _last(j, out)
    if others := [_line(x) for x in jobs["jobs"] if x["id"] != j["id"] and not x.get("finished")]:
        out["other_jobs"] = others
    return out


def _open(j: dict, n: int, s: dict, steps: list[str]) -> dict:
    from ..route.answer import SLOTS
    from ..work import job
    line = job.command(j)
    out: dict = {"now": {"step": n, "of": len(steps), **({"run": line} if line else {"do": s["do"]}), **({"why": s["why"]} if s.get("why") else {})}}
    if steps[n:]:
        out["later"] = steps[n:]
    if slots := {k: v for k, v in SLOTS.items() if k in line}:
        out["fill_in"] = slots
    if j["watch"]:
        out["watch"] = j["watch"]
    return {**out, "when_done": "fivemforge next" if line else "fivemforge next --done", "not_needed": "fivemforge next --skip",
            "next": line or "fivemforge next --done"}


def _last(j: dict, out: dict) -> dict:
    """Every step is done: what is missing before somebody may call it finished."""
    from ..work import job
    at = shell_word(job.place(j["at"])) if out.get("resource") else ""
    if out.get("still_the_template"):
        return {"now": "write what was asked for into the files, beginning with make_it_yours", "next": f"fivemforge check {at}"}
    if missing := [c for c in ("check", "test") if at and c not in out.get("checked", {})]:
        return {"now": f"nobody ran `{missing[0]}` yet", "next": f"fivemforge {missing[0]} {at}"}
    return {"now": "only a person in the game can say the rest", "look_at_in_the_game": j["done"], "next": "fivemforge next --finish"}


def _resource(file: Path, jobs: dict, folder: Path) -> tuple[dict, str]:
    """(what is made and checked, the check to run again)."""
    from ..work import job, made
    out: dict = {"resource": folder.as_posix(), **made.note(folder)}
    if own := made.state(folder).get("own"):
        out["yours"] = own[:8]
    if checked := job.checked(file, jobs, folder):
        out["checked"] = checked
    return out, next(iter(job.stale(file, jobs, folder)), "")


def _without(folder: Path, asked: bool) -> dict:
    """No job here: what can be said from the files alone."""
    from ..resources import find_resources, is_resource
    from ..work import made
    if asked:
        raise ForgeError(f"no job in {folder.resolve().as_posix()}", "a job begins with `plan .. --start`; go to the folder it was started in", next=BEGIN)
    if is_resource(folder):
        state = made.state(folder)
        out = {"resource": folder.resolve().as_posix(), "note": "no job is kept for it", **made.note(folder)}
        if state.get("own"):
            out |= {"made_from": state["kind"], "yours": state["own"][:8]}
        return {**out, "next": f"fivemforge check {shell_word(folder.as_posix())}", "keep_a_job": BEGIN}
    found = {r.name: made.state(r.path) for r in find_resources(folder, 4)[:200]}
    mine = {name: "still the template" if not s["own"] else f"{len(s['own'])} files are yours" for name, s in found.items() if s}
    return {"note": "no job is kept in this folder", **({"made_here": dict(list(mine.items())[:12])} if mine else {}), "next": BEGIN}

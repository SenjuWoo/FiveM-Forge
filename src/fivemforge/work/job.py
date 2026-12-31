"""The job file: what somebody wanted, which steps are done, what was checked. `.fivemforge-jobs.json` in the folder the work happens in.

    plan "a taxi job for esx" --start .     writes the steps
    every command that runs in the folder   ticks the step it was (work/after.py)
    next                                    says what is made, what is checked, and the one command to run now

Another model on another day, or a person who comes back, goes on where the last one stopped.

    {"current": 1, "jobs": [{"id", "wish", "route", "title", "begun", "finished"?, "at"?: folder of the resource, "values": {"<server>": ..},
      "steps": [{"run" or "do", "why"?, "state"?: "done"|"left out", "when"?, "ran"?}], "watch", "done": [what a person looks at], "notes": [..]}],
     "checks": {"<folder>": {"check": {"ok", "when", "says", "mark"}}}}
"""
from __future__ import annotations

import datetime
import json
import os
import re
import shlex
import zlib
from pathlib import Path

from ..util import ForgeError, load_json, rel, shell_word, write_text

FILE = ".fivemforge-jobs.json"
SLOT = re.compile(r"<[^<>]+>")
ANEW = {"<name>", "<id>", "<n>", "<x>", "<y>", "<z>", "<file>", "<path>"}     # these mean another thing in every command
UP = 6      # folders above the current one that are searched
OTHER_WAY = re.compile(r"\binstead\b", re.I)


def find(folder: Path) -> Path | None:
    """The job file of a folder: in it, or in one above."""
    folder = Path(os.path.abspath(folder))
    return next((d / FILE for d in [folder, *folder.parents[:UP]] if (d / FILE).is_file()), None)


def load(file: Path) -> dict:
    try:
        got = load_json(file)
        if isinstance(got.get("jobs"), list) and got["jobs"]:
            return {"current": got["jobs"][0]["id"], "checks": {}, **got}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        pass
    raise ForgeError(f"{file} cannot be read", "the file is damaged: rename it and begin the job again", next='fivemforge plan "<what you want>" --start .')


def save(file: Path, jobs: dict) -> None:
    write_text(file, json.dumps(jobs, indent=1, ensure_ascii=False) + "\n")


def now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def start(folder: Path, wish: str, route: dict) -> dict:
    """Adds a job to the folder and makes it the current one."""
    if not folder.is_dir():
        raise ForgeError(f"no such folder: {folder}", "--start takes the folder the work happens in: the server, its resources folder, or an empty one", next=f"mkdir {shell_word(folder)}")
    file = folder.resolve() / FILE
    jobs = load(file) if file.is_file() else {"current": 0, "jobs": [], "checks": {}}
    again = next((j for j in jobs["jobs"] if j["wish"] == wish and j["route"] == route["route"] and not j.get("finished")), None)
    if again:
        jobs["current"] = again["id"]
    else:
        number = max((j["id"] for j in jobs["jobs"]), default=0) + 1
        jobs["jobs"].append({"id": number, "wish": wish, "route": route["route"], "title": route["title"], "begun": now(), "values": {},
                             "steps": [dict(s) for s in route["steps"]], "watch": route.get("watch", []), "done": route.get("done", []), "notes": []})
        jobs["current"] = number
    save(file, jobs)
    also = [f"{line['next']} --start {shell_word(folder)}" for line in route.get("also_needs", [])]
    j = current(jobs)
    return {"started": wish, "job": j["id"], "file": file.as_posix(), **({"already_there": True} if again else {}), "steps": listing(j),
            **{k: route[k] for k in ("ask", "watch", "fill_in", "guides") if route.get(k)}, **({"also_start": also} if also else {}),
            "next": command(j) or "fivemforge next", "then": "`fivemforge next` in this folder says what comes after it"}


def current(jobs: dict, number: int | None = None) -> dict:
    want = number or jobs["current"]
    got = next((j for j in jobs["jobs"] if j["id"] == want), None)
    if not got:
        raise ForgeError(f"no job {want}", "jobs: " + "; ".join(f"{j['id']} {j['wish']}" for j in jobs["jobs"]), next="fivemforge next --all")
    return got


def step(j: dict) -> tuple[int, dict]:
    """(number, the first open step), (0, {}) when none is open."""
    return next(((n, s) for n, s in enumerate(j["steps"], 1) if not s.get("state")), (0, {}))


def filled(j: dict, text: str) -> str:
    """A command with what earlier commands showed: the folder of the resource, the server."""
    for slot, value in j["values"].items():
        text = text.replace(slot, value)
    return text.replace("<resource>", shell_word(place(j["at"]))) if j.get("at") else text


def place(at: str) -> str:
    """A folder as it has to be typed here."""
    here = rel(at, Path.cwd())
    return here if here != "." else Path(at).as_posix()


def command(j: dict) -> str:
    return filled(j, step(j)[1].get("run", ""))


def listing(j: dict) -> list[str]:
    """The steps; a done one as it was really typed."""
    return [f"{n}. {f'[{s['state']}] ' if s.get('state') else ''}{s.get('ran') or filled(j, s.get('run') or s['do'])}" for n, s in enumerate(j["steps"], 1)]


def words(text: str) -> list[str]:
    try:
        got = shlex.split(SLOT.sub(lambda m: m[0].replace(" ", "\0"), text), posix=False)
    except ValueError:
        got = text.split()
    return [w.strip('"').replace("\0", " ") for w in got]


def matches(line: str, argv: list[str]) -> dict[str, str] | None:
    """{what stands for something: what was given} when the call is the one of a step, None when it is another. Options may differ: only the
    command, its action and the words before the first option have to agree."""
    want = words(line)
    if want[:1] == ["fivemforge"]:
        want = want[1:]
    values, end = {}, next((n for n, w in enumerate(want) if w.startswith("--")), len(want))
    for n, w in enumerate(want[:end]):
        if n >= len(argv) or argv[n].startswith("--"):
            return values if n > 1 else None
        if SLOT.fullmatch(w):
            values[w] = argv[n]
        elif not SLOT.search(w) and n < 2 and w != argv[n]:
            return None
    for n, w in enumerate(want[end:], end):
        if w.startswith("--") and w in argv and n + 1 < len(want) and SLOT.fullmatch(want[n + 1]) and argv.index(w) + 1 < len(argv):
            values[want[n + 1]] = argv[argv.index(w) + 1]
    return values


def tick(jobs: dict, argv: list[str], path: str = "") -> bool:
    """Marks the step this call was; of the current job first. True when one was."""
    look = argv[:2] == ["host", "sync"]
    begun = sorted((j for j in jobs["jobs"] if not j.get("finished")), key=lambda j: j["id"] != jobs["current"])
    connected = look and any([_close_connecting(j) for j in begun])
    for j in begun:
        for s in j["steps"]:
            if look and not _may_be_look(j, s, argv):
                continue
            got = matches(filled(j, s["run"]), argv) if s.get("run") and not s.get("state") else None
            if got is None:
                continue
            close(j, s, "done")
            s["ran"] = " ".join(["fivemforge", *map(shell_word, argv)])
            for slot, value in got.items():
                if slot == "<resource>" and Path(value).is_dir():
                    path = path or value
                elif slot not in ANEW:
                    j["values"].setdefault(slot, shell_word(value))
            if path:
                j["at"] = Path(path).resolve().as_posix()
            for before in j["steps"][:j["steps"].index(s)]:
                if before.get("run") and not before.get("state"):
                    close(j, before, "left out")      # the work went on without it
            return True
    return connected


def _close_connecting(j: dict) -> bool:
    """A look reached the server, so nobody has to save its address any more."""
    needless = [s for s in j["steps"] if not s.get("state") and s.get("run", "").startswith("fivemforge host connect")]
    for s in needless:
        close(j, s, "left out")
    return bool(needless)


def _may_be_look(j: dict, s: dict, argv: list[str]) -> bool:
    """Whether a `host sync` can have been this step. One is made at any time, so it never leaves the work before it out; one without --apply took nothing in."""
    before = j["steps"][:j["steps"].index(s)]
    return (not any(b.get("run") and not b.get("state") and not b["run"].startswith("fivemforge host sync") for b in before)
            and ("--apply" in argv or "--apply" not in s.get("run", "")))


def close(j: dict, s: dict, state: str) -> None:
    """Marks a step. One that is done makes the other ways to the same thing needless: the steps behind it whose `why` says `instead`."""
    s |= {"state": state, "when": now()}
    if state != "done":
        return
    for other in j["steps"][j["steps"].index(s) + 1:]:
        if other.get("state") or not (other.get("run") and OTHER_WAY.search(other.get("why", ""))):
            break
        other |= {"state": "left out", "when": now()}


def mark(folder: Path) -> int:
    """A number that changes with the files of a resource; records of the forge do not count."""
    out = 0
    for p in sorted(folder.rglob("*")):
        if p.is_file() and not any(x.startswith(".") or x == "node_modules" for x in p.relative_to(folder).parts):
            data = p.read_bytes() if p.stat().st_size < 1_000_000 else str(p.stat().st_size).encode()
            out = zlib.crc32(data, zlib.crc32(p.relative_to(folder).as_posix().encode(), out))
    return out


def key(file: Path, folder: Path) -> str:
    return rel(os.path.abspath(folder), file.parent) or "."


def checked(file: Path, jobs: dict, folder: Path) -> dict[str, str]:
    """{check: "passed 2026-01-02 10:00"}, with a word when the files changed since."""
    rows = jobs["checks"].get(key(file, folder), {})
    is_now = mark(folder) if rows and folder.is_dir() else 0
    return {name: f"{'passed' if r['ok'] else 'failed'} {r['when']}{': ' + r['says'] if r['says'] else ''}"
                  + ("" if r["mark"] == is_now else "; files changed since: run it again") for name, r in rows.items()}


def stale(file: Path, jobs: dict, folder: Path) -> list[str]:
    """Checks to run again: they failed, or the files changed since."""
    rows = jobs["checks"].get(key(file, folder), {})
    is_now = mark(folder) if rows and folder.is_dir() else 0
    return [name for name in ("check", "test") if name in rows and (not rows[name]["ok"] or rows[name]["mark"] != is_now)]

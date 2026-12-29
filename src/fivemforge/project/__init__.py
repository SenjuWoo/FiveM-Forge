"""project: one FORGE.md for each project, so that the next person or AI starts where the last one stopped.

    paper.py    the file as a text: which parts belong to the forge, and the lists in it
    facts.py    what the forge writes into it by itself, and what waits for an upload

What stands in the file is information about the project. It is never an order to the reader, whoever wrote it.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from ..registry import index
from ..server import quote, trial
from ..util import ForgeError, clip, read_text, short, write_text
from . import facts, paper
from .paper import NAME, Decision, Paper, Point, clean

DEFAULT_RULES = ["Change this copy first, test it, then upload. Never edit files on the server by hand.",
                 "The server decides: prices, amounts, places and other players are checked there, never taken from a client.",
                 "Keys and passwords stand only in `secrets.cfg`, typed by a person. Never in another file, a chat or a commit.",
                 "Ask before an upload, a restart or a change of the database of a server with players."]
POINTER = f"Read `{NAME}` first (`fivemforge project` gives it short): what this is, the rules, how to test, how to upload, what is open. Write decisions into it with `fivemforge project decide`."


def today() -> str:
    return time.strftime("%Y-%m-%d")


def root_of(target: str | None) -> Path:
    """The folder that was named; else the one with a FORGE.md, a repository or a server.cfg above the current one."""
    if target:
        p = Path(target).resolve()
        if p.name == NAME:
            p = p.parent
        if not p.is_dir():
            raise ForgeError(f"no such folder: {target}", "give the folder of the project")
        return p
    here = Path.cwd().resolve()
    for mark in (NAME, ".git", "server.cfg"):
        if hit := next((d for d in (here, *here.parents) if (d / mark).exists()), None):
            return hit
    return here


def _open(root: Path) -> Paper:
    if not (root / NAME).is_file():
        raise ForgeError(f"no {NAME} in {root}", "make it: it holds what the project is, the rules, the decisions and what is open",
                         next=f'fivemforge project init {quote(root)} --what "<one sentence: what this server is>"')
    p = Paper(root / NAME)
    if not p.ours:
        raise ForgeError(f"{root / NAME} was not made by the forge", "rename it, or let `project init --force` add the parts of the forge at its end; nothing in it is lost",
                         next=f"fivemforge project init {quote(root)} --force")
    return p


def init(root: Path, what: str = "", rules: list[str] | None = None, force: bool = False) -> dict:
    """Make the file, or write the part with the facts again."""
    rules, path, body = [clean(r, "rule") for r in rules or []], root / NAME, facts.text(root)
    if path.is_file():
        p = Paper(path)
        if not p.ours:
            if not force:
                _open(root)
            empty = paper.new("x", "", body, [])
            p.text = p.text.rstrip() + "\n\n" + empty[empty.index("<!-- forge:facts"):empty.index("## Notes")]
        p.put("facts", body)
        for name in ("decisions", "open"):
            if f"<!-- forge:{name}" not in p.text:
                p.text = f"{p.text.rstrip()}\n\n## {name.title()}\n\n<!-- forge:{name}: {paper.SECTIONS[name]} -->\n{'None yet.' if name == 'decisions' else 'Nothing.'}\n<!-- /forge:{name} -->\n"
        for r in rules:
            p.add_rule(r)
        p.save()
        return {"file": str(path), "done": "the part with the facts is new; rules, decisions and notes are as they were", "next": f"fivemforge project check {quote(root)}"}
    title = root.name
    sentence = clean(what, "sentence") if what else "<One sentence: what this server is, for whom, and what is special about it.>"
    write_text(path, paper.new(title, sentence, body, rules or DEFAULT_RULES))
    out = {"file": str(path), "rules": "yours" if rules else "four that fit every server; change them in the file or add one with `project rule`", **_pointer(root)}
    if not what:
        out["ask_the_person"] = ["What is this server, in one sentence? It goes into the second line of the file.", "Which rules count here: who decides, what must nobody touch?"]
    return {**out, "next": f"fivemforge project {quote(root)}"}


def _pointer(root: Path) -> dict:
    """AGENTS.md is what an AI reads by itself; it has to name the file. One that exists belongs to somebody."""
    p = root / "AGENTS.md"
    if not p.exists():
        write_text(p, f"# {root.name}\n\n{POINTER}\n")
        return {"agents_md": "made; AIs read it by themselves, and it sends them to FORGE.md"}
    return {} if NAME in read_text(p) else {"agents_md": f"add this line to AGENTS.md, which AIs read by themselves: {POINTER}"}


def brief(root: Path) -> dict:
    """What somebody has to know before he begins, in 2 KB."""
    p = _open(root)
    m = re.search(r"^# (.+)\n+(?!<!--|#)(.+)", p.text)
    points = [x for x in p.points() if not x.done]
    decided = [d for d in p.decisions() if not d.state]
    out: dict = {"project": m[1].strip() if m else root.name, "what": short(m[2], 200) if m else None,
                 "rules": clip([short(r, 140) for r in p.rules()], 6, f"all of them stand in {NAME}"),
                 "open": clip([f"{x.no}. {short(x.text, 110)}" for x in points], 5, NAME),
                 "last_decisions": [f"{d.no}. {short(d.text, 110)}" for d in decided[-3:]], **facts.waiting(root)}
    if tried := trial.read(root):
        out["open_try"] = f"{len(tried['files'])} files lie on the server for a try only: fivemforge dev stop"
    if last := out.get("last_upload"):
        out["last_upload"] = {k: last[k] for k in ("n", "at", "what", "state", "files") if k in last}
    out["file"] = str(p.path)
    out["next"] = _next(root, out)
    return {k: v for k, v in out.items() if v not in (None, [], {})}


def _next(root: Path, out: dict) -> str:
    here = quote(root)
    if "open_try" in out:
        return f"fivemforge dev stop --server {here}"
    if (out.get("last_upload") or {}).get("state") == "unfinished":
        return f"fivemforge host history --server {here}"
    if "waits_for_upload" in out:
        return f"fivemforge host plan --server {here}"
    return f"fivemforge project check {here}"


def decide(root: Path, text: str, why: str = "", about: str = "", replaces: int | None = None) -> dict:
    p = _open(root)
    rows = p.decisions()
    if replaces is not None:
        old = next((d for d in rows if d.no == replaces), None)
        if not old:
            raise ForgeError(f"there is no decision {replaces}", "the numbers stand in the table: " + (", ".join(str(d.no) for d in rows) or "none yet"))
    new = Decision(max((d.no for d in rows), default=0) + 1, today(), clean(text, "decision"), clean(why, "reason") if why else "", clean(about, "name") if about else "")
    if replaces is not None:
        old.state = f"replaced by {new.no}"
    p.set_decisions([*rows, new])
    p.save()
    return {"decision": new.no, "text": new.text, **({"replaces": replaces} if replaces is not None else {}), "file": str(p.path),
            **({} if why else {"note": "without --why nobody will know later whether it still counts"}), "next": f"fivemforge project {quote(root)}"}


def rule(root: Path, text: str) -> dict:
    p = _open(root)
    p.add_rule(clean(text, "rule"))
    p.save()
    return {"rules": p.rules(), "file": str(p.path)}


def open_point(root: Path, text: str) -> dict:
    p = _open(root)
    rows = p.points()
    new = Point(max((x.no for x in rows), default=0) + 1, clean(text, "point"), today())
    p.set_points([*rows, new])
    p.save()
    return {"open": new.no, "text": new.text, "file": str(p.path), "next": f"fivemforge project done {new.no} --in {quote(root)}"}


def done(root: Path, number: int) -> dict:
    p = _open(root)
    rows = p.points()
    hit = next((x for x in rows if x.no == number), None)
    if not hit:
        raise ForgeError(f"there is no point {number}", "open are: " + ("; ".join(f"{x.no}. {short(x.text, 60)}" for x in rows if not x.done) or "none"))
    if hit.done:
        return {"done": number, "note": f"it was done on {hit.done}"}
    hit.done = today()
    p.set_points(rows)
    p.save()
    return {"done": number, "text": hit.text, "still_open": sum(not x.done for x in rows), "file": str(p.path)}


# ---- project check ----------------------------------------------------------------------------------------------------


def check(root: Path) -> dict:
    """What in the file is no longer true, and what must not stand in it."""
    p = _open(root)
    names = {r.name for r in facts.resources_of(root)}
    found = _secrets(p) + _lost(p, root, names) + _commands(p)
    if p.part("facts").strip() != facts.text(root).strip():
        found.append({"level": "note", "what": "the part `What it is` is older than the project", "fix": f"fivemforge project init {quote(root)}"})
    if "<One sentence:" in p.text:
        found.append({"level": "note", "what": "nobody has written what this server is", "fix": f"write it into the second line of {NAME}"})
    dated = [x for x in p.points() if not x.done and x.date < time.strftime("%Y-%m-%d", time.localtime(time.time() - 60 * 86400))]
    found += [{"level": "note", "what": f"open since {x.date}: {x.no}. {short(x.text, 80)}", "fix": f"still true? else: fivemforge project done {x.no}"} for x in dated[:5]]
    wrong = [f for f in found if f["level"] != "note"]
    return {"ok": not wrong, "checked": "keys and addresses, names of resources and files, forge commands, the facts, old open points", "found": found, "file": str(p.path),
            **({"next": found[0]["fix"]} if found and found[0]["fix"].startswith("fivemforge ") else {})}


def _line(p: Paper, at: int) -> int:
    return p.text.count("\n", 0, at) + 1


def _secrets(p: Paper) -> list[dict]:
    from ..leaks import find, named
    rows = [{"level": "error", "line": _line(p, at), "what": f"this looks like a key: {what}", "fix": "take it out and make a new key: this file is in git and was read by others"}
            for what, at in [*find(p.text), *named(p.text)]]
    return rows + [{"level": "warning", "line": _line(p, m.start()), "what": "an address of a server or a person", "fix": "write its name instead; `fivemforge host connect` keeps the address on this PC"}
                   for m in list(paper.ADDRESS.finditer(p.text))[:5]]


def _lost(p: Paper, root: Path, names: set[str]) -> list[dict]:
    """Names in `backticks` and in the column About that are nowhere any more. The part of the forge is compared as a whole."""
    ours = p.part("facts")
    text = p.text.replace(ours, "\n" * ours.count("\n")) if ours else p.text
    rows = []
    for m in re.finditer(r"`([^`\n]+)`", text):
        word = m[1].strip()
        if re.fullmatch(r"[\w\[\]().\- ]+(?:/[\w\[\]().\- *]+)+/?", word) and "*" not in word:
            first = word.split("/")[0]
            if not (root / word).exists() and not (root / "resources" / word).exists() and first not in names and not any((r / word).exists() for r in _homes(root)):
                rows.append((_line(p, m.start()), f"`{word}` is not there"))
            elif first in names and not (_home(root, first) / word.partition("/")[2]).exists():
                rows.append((_line(p, m.start()), f"`{word}` is not there"))
    for d in p.decisions():
        for word in re.split(r"[,\s]+", d.about):
            if re.fullmatch(r"[\w-]+[_-][\w-]+", word) and word not in names and not d.state:
                rows.append((_line(p, p.text.find(f"| {d.no} |")), f"decision {d.no} is about {word}, and no resource has that name"))
    return [{"level": "warning", "line": at, "what": what, "fix": "a new name, or is the sentence out of date?"} for at, what in rows[:20]]


def _homes(root: Path) -> list[Path]:
    return [d for d in ((root / "resources") if (root / "resources").is_dir() else root).glob("[[]*]") if d.is_dir()]


def _home(root: Path, name: str) -> Path:
    return next(r.path for r in facts.resources_of(root) if r.name == name)


def _commands(p: Paper) -> list[dict]:
    """Forge commands in the file that do not exist."""
    known = index()
    rows = []
    for m in re.finditer(r"fivemforge ([a-z][\w-]*)", p.text):
        if m[1] not in known:
            rows.append({"level": "warning", "line": _line(p, m.start()), "what": f"there is no command `fivemforge {m[1]}`", "fix": "fivemforge capabilities"})
    return rows[:5]

"""The four steps between "changed" and "uploaded": look, run, start, read. They inform; `host push` works without them.

    look(project, names)    which test each changed resource needs and what is proven for these files. Changes nothing but a level a person chose
    run(job)                the tests that need no game
    start(job, ..)          the test server with the changed resources in it, and the questions for the person
    read(project, wait)     what the logs say about it: answers, remarks, errors, crashes; waits for the person when asked to
"""
from __future__ import annotations

import json
import re
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

from .. import probe
from ..resources import Resource, is_resource
from ..server import artifacts, devcopy, logs, looked, process, quote, settings, startup
from ..util import ForgeError, clip, load_json, read_text, short
from . import hearing, notes, room, what

MEASURED = "probe"


@dataclass
class Job:
    project: Path
    known: dict[str, Resource]
    change: what.Change
    needs: dict[str, list[what.Need]]
    levels: dict[str, str]                  # resource -> the level that counts: of the files, or the one a person chose
    named: str = ""                         # the words that ask for the same resources again

    def resources(self) -> list[Resource]:
        return [self.known[n] for n in self.needs]

    def wanted(self, *levels: str) -> list[Resource]:
        return [self.known[n] for n, level in self.levels.items() if level in levels]


def job(folder: str | None, names: list[str], since: str = "", level: str = "") -> Job:
    project = Path(folder or ".").resolve()
    if not project.is_dir():
        raise ForgeError(f"no folder {project}", "give the project folder with --server")
    paths = [Path(n).resolve() for n in names if "/" in n or "\\" in n or is_resource(Path(n))]
    one = paths[0] if paths and not folder else project if is_resource(project) else None
    if one:
        project = _home(one)
    names = [Path(n).resolve().name if "/" in n or "\\" in n or Path(n).resolve() in paths else n for n in names] or ([one.name] if one else [])
    known = what.resources_of(project)
    if missing := [n for n in names if n not in known]:
        raise ForgeError(f"no resource {', '.join(missing)} in {project}", f"there are {', '.join(sorted(known)[:12]) or 'none'}", next=again(project))
    change = _change(project, known, names, since)
    needs = {n: what.needs(known[n], files) for n, files in change.files.items()}
    levels = {n: what.top(rows) for n, rows in needs.items()}
    chosen = _chosen(project, known, levels, level if names else "", names)
    if level and not names:
        raise ForgeError("--level is for the resources you name", f"fivemforge preflight <resource> --level {level}", next=again(project))
    named = "".join(f" {quote(n)}" for n in names) + (f" --since {quote(since)}" if since else "")
    return Job(project, known, change, needs, {**levels, **chosen}, named)


def again(project: Path, step: str = "", named: str = "") -> str:
    """The command for the next step, also from another folder than the project."""
    return "fivemforge preflight" + (f" {step}" if step else "") + named + ("" if project_of(None) == project else f" --server {quote(project)}")


def project_of(folder: str | None) -> Path:
    here = Path(folder or ".").resolve()
    return _home(here) if is_resource(here) else here


def _home(res: Path) -> Path:
    """The project a resource lies in: with its server, else the git folder around it, else the resource alone."""
    return startup.server_of(res) or looked.project(res) or what.git_folder(res) or res


def _change(project: Path, known: dict, names: list[str], since: str) -> what.Change:
    if not what.git_folder(project):
        if not names:
            raise ForgeError("without git nobody knows what changed here", "name the resources: fivemforge preflight <resource>; or keep the project in git",
                             next="fivemforge preflight <resource>")
        out = what.Change(project)
        for n in names:
            out.files[n], out.at[n] = list(known[n].files), known[n].path
        return out
    out = what.changed(project, since)
    if names:
        out.config, out.gone = [], []
        out.files = {n: out.files.get(n) or list(known[n].files) for n in names}
        out.at = {n: known[n].path for n in names}
    return out


def _chosen(project: Path, known: dict, levels: dict, level: str, names: list[str]) -> dict[str, str]:
    """The levels a person set for these very files; a new one is written down as theirs."""
    kept = notes.read(project).get("chosen")
    kept = {n: row for n, row in kept.items() if isinstance(row, dict)} if isinstance(kept, dict) else {}
    if level:
        kept.update({n: {"level": level, "by": "a person", "files": notes.mark(known[n])} for n in names})
        notes.remember(project, chosen=kept)
    return {n: kept[n]["level"] for n in levels if n in kept and kept[n].get("level") in what.LEVELS and kept[n].get("files") == notes.mark(known[n])}


# ---- look -----------------------------------------------------------------------------------------------------------------------------


def look(j: Job, full: bool = False) -> dict:
    rows = [_row(j, r) for r in j.resources()]
    open_ = [r for r in rows if not r["proven"]]
    out = {"ok": True, "since": j.change.since or "no git: every file counts", "resources": rows if full else clip(rows, 15)["items"]}
    if len(out["resources"]) < len(rows):
        out["not_shown"] = f"{len(rows) - len(out['resources'])} more: --full"
    if j.change.config:
        out["server_files"] = {"files": j.change.config, "needs": "a real server starts with them: fivemforge server scan"}
    if j.change.gone:
        out["gone"] = {"resources": j.change.gone, "needs": "nothing else may still ask for them: fivemforge check ."}
    if not rows and not j.change.config and not j.change.gone:
        return {**out, "note": "nothing is changed"}
    if all(r["level"] == "none" for r in rows) and not j.change.config and not j.change.gone:
        return {**out, "note": "nothing to test"}
    return {**out, "next": _next(open_, j)}


def standing(j: Job) -> dict:
    """The row of the one resource this job is about."""
    return _row(j, j.resources()[0])


def _row(j: Job, res: Resource) -> dict:
    level, needs, state = j.levels[res.name], j.needs[res.name], notes.current(j.project, res, j.known)
    by_files = what.top(needs)
    row = {"resource": res.name, "level": level, "means": what.MEANS[level], "because": [n.shown() for n in needs if n.level != "none"][:6],
           **({"level_by": f"a person; the files say {by_files}"} if level != by_files else {}),
           "state": state["state"], **{k: state[k] for k in ("stale", "was", "failed", "when", "said") if state.get(k)}, "proven": level == "none" or notes.good(state, level)}
    if not row["proven"]:
        row["next"] = _next_for(j, res, state, needs, level)
    return row


def _next_for(j: Job, res: Resource, state: dict, needs: list, level: str) -> str:
    """Cheap tests first: what fails without the game needs no person."""
    if state.get("not_looked_at") and not state.get("failed"):
        return f"fivemforge ui {quote(str(res.path))} --new"
    offline = any(n.level == "offline" for n in needs)
    return again(j.project, "run" if offline and not notes.good(state, "offline") or level == "offline" else "start", f" {quote(res.name)}")


def _next(open_: list[dict], j: Job) -> str:
    if not open_:
        return again(j.project).replace("preflight", "host plan", 1) if looked.project(j.project) else "fivemforge package <resource>"
    steps = [r["next"].split()[2] for r in open_ if r["next"].startswith("fivemforge preflight ")]
    return again(j.project, "run" if "run" in steps else "start", j.named) if steps else open_[0]["next"]


def states(project: Path, since: str) -> dict[str, dict]:
    """For `host plan`: {resource: {"level", "state", "proven"}} of what would go up."""
    j = job(str(project), [], since)
    return {r["resource"]: {k: r[k] for k in ("level", "state", "stale", "failed", "proven", "next") if k in r} for r in (_row(j, x) for x in j.resources())}


# ---- run ------------------------------------------------------------------------------------------------------------------------------


def run(j: Job, pictures: str | None, force: bool = False) -> dict:
    """Everything a change needs that no game is needed for."""
    from ..cli import answer

    rows = []
    for res in j.resources():
        if j.levels[res.name] == "none":
            continue
        parts = {n.part for n in j.needs[res.name]}
        calls, skipped = _calls(res, parts, pictures, force)
        proofs, failed = {}, {}
        for what_, argv in calls.items():
            try:
                got = answer(argv)
            except ForgeError as e:
                got = {"ok": False, "error": str(e)}
            good = not isinstance(got, dict) or bool(got.get("ok", True))
            proofs[what_] = "ok" if good else "failed"
            if not good:
                failed[what_] = {"said": short(_said(got) or "see the command itself", 300), "next": "fivemforge " + " ".join(quote(a) for a in argv)}
        notes.write(j.project, res, j.known, "untested" if failed or not calls else "offline", proofs=proofs,
                    not_looked_at="ui" in skipped)
        rows.append({"resource": res.name, "ok": not failed, "proofs": proofs, **({"failed": failed} if failed else {}), **({"left_out": skipped} if skipped else {}),
                     **({"look_at": str(Path(pictures or "preflight_pictures") / res.name)} if "ui" in calls else {})})
    bad = [r for r in rows if not r["ok"]]
    if not rows:
        return {"ok": True, "note": "nothing to test"}
    out = {"ok": not bad, "resources": rows}
    return {**out, "next": next(iter(bad[0]["failed"].values()))["next"] if bad else look(j).get("next", again(j.project))}


def _said(got) -> str:
    """The first words of a failure, however the command lays them out."""
    if isinstance(got, str):
        return got
    if isinstance(got, list):
        return next((x for row in got if (x := _said(row))), "")
    if isinstance(got, dict):
        return next((x for k in ("message", "error", "text", "errors", "failures", "findings", "items", "load", "problems") if (x := _said(got.get(k)))), "")
    return ""


def _calls(res: Resource, parts: set[str], pictures: str | None, force: bool) -> tuple[dict[str, list[str]], dict[str, str]]:
    at, skipped = str(res.path), {}
    calls = {"check": ["check", at, "--level", "error"]}
    if parts & {"script", "server code", "feel", "players"}:
        if any(f.endswith("_spec.lua") for f in res.files):
            calls["test"] = ["test", at]
        calls["boot"] = ["boot", at, *(["--players", "2"] if "players" in parts else [])]
    if "server code" in parts:
        if startup.declared(res):
            skipped["real"] = "it needs other resources, which the genuine server without a key cannot load: boot tries them together"
        elif not artifacts.probe("legacy")["ready"]:
            skipped["real"] = "fivemforge setup fxserver brings the genuine server"
        else:
            calls["real"] = ["real", at]
    if "page" in parts:
        if any(f.startswith("tests/ui/") for f in res.files):
            calls["ui"] = ["ui", at, "--out", str(Path(pictures or "preflight_pictures") / res.name), *(["--force"] if force else [])]
        else:
            skipped["ui"] = f"there is no scenario for the page yet: fivemforge ui {quote(at)} --new"
    if "database" in parts and (sql := [str(res.path / f) for f in res.files if f.endswith(".sql")]):
        calls["db check"] = ["db", "check", *sql]
    return calls, skipped


# ---- start ----------------------------------------------------------------------------------------------------------------------------


def start(j: Job, into: str | None, port: int | None, wait: float, ask: list[str], commands: list[str], at: str | None) -> dict:
    wanted = devcopy.by_need(j.wanted("server", "game", "players") or j.wanted("offline") or (j.resources() if j.named else []))
    before, said = notes.read(j.project), hearing.unread(j.project)
    if not wanted:
        back = [n for n, mark in (before.get("loaded_as") or {}).items() if n in before.get("testing", {}) and n in j.known and notes.mark(j.known[n]) != mark]
        if not back:
            return {"ok": True, "note": "nothing to test", **({"said": said} if said else {})}
        return {**start(job(str(j.project), back), into, port, wait, ask, commands, at), "note": f"{', '.join(back)} is back as it was; the test server has it that way now"}
    from . import tidy

    look_too = _for_the_look(j, wanted)
    server, names = room.folder(j.project, into), room.closure([*wanted, *(j.known[n] for n in look_too)], j.known)
    running = server.is_dir() and process.state(server)["running"]
    if running and room.needs_new_start([r.name for r in wanted], names, j.known, before):
        process.stop(server)                # everything from the beginning, in its order
        running = False
    same = j.named + "".join(f" {flag} {_text(x)}" for flag, rows in (("--ask", ask), ("--run", commands), ("--at", [at] if at else [])) for x in rows)
    redo = again(j.project, "start", same)
    port = room.port_of(server) if running else port or room.free_port()
    questions = _questions(j, wanted, ask)
    log, counts = room.log_so_far(server), _changed_with(j, wanted, names, before)
    aside = tidy.put_aside(j.project, server, j.known)
    made = room.make(j.project, server, names, [r.name for r in wanted], port, {"ask": questions, **_scene(wanted, commands, at)})
    if other := room.same(wanted, server):
        raise ForgeError(f"the copy of {', '.join(other)} is not what the project holds", "an encrypted resource or a file another program holds open; "
                         "close that program and start again", next=redo)
    notes.remember(j.project, loaded_as={n: notes.mark(j.known[n]) for n in names}, began=time.time(), log=log, started_as=same, counts=counts, unread=said, given=[], testing={r.name: notes.mark(r) for r in wanted}, asked={q["id"]: q["text"] for q in questions})
    still_on = running and any(n.part == "asset" for r in wanted for n in j.needs[r.name])
    out = {"ok": True, **({"said": said} if said else {}), "server": str(server), "testing": [r.name for r in wanted], "with": [n for n in names if n not in {r.name for r in wanted}],
           **({"for_the_look": look_too} if look_too else {}), **({"gone_from_the_project_and_kept": aside} if aside else {}), **({"warnings": made["warnings"]} if made.get("warnings") else {})}
    if not room.has_key(server):
        return {**out, "phase": "waits for the licence key", "why": "Cfx.re lets no FiveM server start without a key, also not one that only this PC can reach",
                "open_for_them": [process.KEY_PAGE, str(room.key_file())],
                "do": ["open both for the person: they make a free key on the page, paste it between the quotes in the file and save. Never into a chat, and not the "
                       "key of the live server", "this is asked once: every later test server on this PC takes the key from there"],
                "next": redo}
    out.update(room.need_database(server, names))
    seen = room.up(server, [r.name for r in wanted], wait)
    errors, old = hearing.parted(room.about(seen["problems"], names), counts)
    if not seen["ready"]:
        if seen["phase"] != "starting":
            room.stop(j.project)
        return {**out, "ok": False, "phase": seen["phase"], "reason": seen["reason"] or "it did not get ready", **({"fix": seen["fix"]} if seen["fix"] else {}),
                "errors": [_error(e) for e in errors][:8], **_old(old), "next": f"fivemforge server logs {quote(server)}"}
    for r in wanted:
        mine = _mine(errors, r, j.known)
        if r.name in seen["started"]:
            notes.write(j.project, r, j.known, "ran on a server", proofs={"server": "failed" if mine else "ok"})
    idle = [r.name for r in wanted if r.name not in seen["started"]]
    return {**out, "ok": not errors and not idle, "phase": "ready", **_old(old), **({"errors": [_error(e) for e in errors][:8]} if errors else {}),
            **({"did_not_start": idle} if idle else {}), **_for_the_person(j, wanted, server, questions, still_on)}


def _old(errors: list[dict]) -> dict:
    return {"errors_elsewhere": [_error(e) for e in errors][:4]} if errors else {}      # in what is loaded and not changed: no fault of this change


def _text(x: str) -> str:
    """A text as one argument, for the shells and for a line over MCP: in single quotes when it holds double ones."""
    return f'"{x}"' if '"' not in x else f"'{x}'" if "'" not in x else '"' + x.replace('"', '\\"') + '"'


def _error(e: dict) -> dict:
    return {k: e[k] for k in ("text", "source", "means", "fix") if e.get(k)}


def _for_the_person(j: Job, wanted: list[Resource], server: Path, questions: list[dict], still_on: bool) -> dict:
    levels = {j.levels[r.name] for r in wanted}
    if not levels & {"game", "players"} and not questions:
        return {"next": again(j.project, "read")}
    assets = [r for r in wanted if any(n.part == "asset" for n in j.needs[r.name])]
    at = f" --server {quote(server)}"
    do = [room.join_line(server) + ("; a game that is still connected leaves and joins again, or it keeps the old files" if still_on else "")]
    if "players" in levels:
        do.append("two players are needed. On this PC alone: a second game with FiveM.exe -cl2 (Legacy); both have the same identifiers")
    worn = [f"fivemforge live ped {name} --wear{at}  (puts the player into the ped; --clear gives the old one back)" for r in assets for name in _peds(r)][:3]
    do += [f"then, here: fivemforge probe run {quote(_copy(server, r.name))} --server {quote(server)}  (loads every asset in that game and measures it)" for r in assets[:5]]
    if questions:
        do.append(f"the game shows {len(questions)} question{'s' * (len(questions) > 1)}: Y is yes, N is no, and after a no there is room to type what is wrong")
    do.append("at the end it asks for anything else to change; later: /preflight and the words, there where it is; /preflight alone asks again")
    link = {"open_for_them": [room.join_link(server)]} if settings(server)["edition"] == "legacy" else {}
    return {"do": do, **link, "questions": [q["text"] for q in questions],
            "while_they_play": [*worn, f"fivemforge live shot{at} --out shot.jpg", f"fivemforge live errors{at}", f"fivemforge live where{at}"],
            "after_a_change": again(j.project, "start", notes.read(j.project)["started_as"]),
            "a_local_test_cannot_show": list(room.LOCAL_ONLY), "next": again(j.project, "read", " --wait 600" if questions else "")}


def _for_the_look(j: Job, wanted: list[Resource]) -> list[str]:
    from . import tidy

    seen = any(n.part == "asset" for r in wanted for n in j.needs[r.name])
    return [n for n in tidy.for_the_look(j.project, j.known) if n not in {r.name for r in wanted}] if seen else []


def _peds(res: Resource) -> list[str]:
    """The add-on peds of a resource; a list that cannot be read is for `check` to name."""
    try:
        return [e["name"] for e in probe.peds_in(res, set())[0]]
    except ValueError:
        return []


def _copy(server: Path, name: str) -> Path:
    return next((r.path for r in what.find_resources(server / "resources") if r.name == name), server / "resources" / name)


def _own(res: Resource) -> dict:
    """tests/preflight.json of a resource: {"ask": [..], "commands": [..], "at": [x, y, z, heading]}"""
    file = res.path / "tests" / "preflight.json"
    if not file.is_file():
        return {}
    try:
        got = load_json(file)
        if isinstance(got, dict) and all(isinstance(got.get(k, []), list) and all(isinstance(x, str) for x in got.get(k, [])) for k in ("ask", "commands")):
            return got
    except (ValueError, TypeError) as e:
        raise ForgeError(f"{file} cannot be read: {e}", 'it looks like {"ask": ["Does the door open?"], "commands": [], "at": [0, 0, 72]}') from e
    raise ForgeError(f"{file}: ask and commands are lists of texts", '{"ask": ["Does the door open when you press E?"]}')


def _questions(j: Job, wanted: list[Resource], ask: list[str]) -> list[dict]:
    """One short question for one thing. Without any of somebody, what the files themselves raise."""
    rows = []
    for r in wanted:
        mine = [q.removeprefix(f"{r.name}:").strip() for q in ask if q.strip() and q.startswith(f"{r.name}:") or q.strip() and r is wanted[0] and q.partition(":")[0] not in j.known]
        mine += _own(r).get("ask", [])
        if not mine:
            mine = [f"It {n.why}. Does that look and feel right?" for n in j.needs[r.name] if n.part == "feel"]
            mine += [f"It has to do with {n.why.removeprefix('uses ')}. Do both players see the same?" for n in j.needs[r.name] if n.part == "players"]
        if not mine and j.levels[r.name] in ("game", "players"):
            mine = ["Does it look right, from all sides?" if any(n.part == "asset" for n in j.needs[r.name]) else "Does it do what it should?"]
        rows += [{"resource": r.name, "id": f"{zlib.crc32(f'{r.name} {q}'.encode()):08x}", "text": short(q.replace("|", "/"), 160)} for q in dict.fromkeys(mine)]
    return rows


def _scene(wanted: list[Resource], commands: list[str], at: str | None) -> dict:
    own = [_own(r) for r in wanted]
    spot = next((o["at"] for o in own if o.get("at")), None)
    if at:
        spot = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", at)]
    if spot is not None and not (isinstance(spot, list) and len(spot) in (3, 4) and all(isinstance(x, (int, float)) for x in spot)):
        raise ForgeError(f"{at or spot} is no place", "--at x,y,z or x,y,z,heading")
    return {"commands": [*commands, *(c for o in own for c in o.get("commands", []))], **({"at": [float(x) for x in spot]} if spot else {})}


# ---- read -----------------------------------------------------------------------------------------------------------------------------


def read(project: Path, log: str | None = None, wait: float = 0) -> dict:
    hearing.wait(project, wait)
    kept = notes.read(project)
    if not kept.get("testing") or not kept.get("server"):
        raise ForgeError("no test was started for this project", "fivemforge preflight says what needs one", next=again(project))
    server, known, redo = Path(kept["server"]), what.resources_of(project), again(project, "start", kept.get("started_as") or "")
    heard = hearing.listen(kept, log)
    said = [*(kept.get("unread") or []), *heard.said]
    notes.remember(project, unread=[], given=heard.said)
    out = {"ok": False, **({"said": said} if said else {})}
    wanted = [known[n] for n in kept["testing"] if n in known]
    stale = [r.name for r in wanted if notes.mark(r) != kept["testing"][r.name]]
    if stale:
        return {**out, "note": f"{', '.join(stale)} changed since the test began, so its result says nothing about the files as they are now", "next": redo}
    names = [r.name for r in wanted]
    ran = room.started(names, heard.server)
    if not ran:
        return {**out, "note": f"the test server has not started {', '.join(names)} since this test began, so nothing is proven", "next": redo}
    errors, old = hearing.parted(heard.errors(list(kept.get("loaded_as") or names)), kept.get("counts") or names)
    signs = heard.signs()
    rows = [_result(project, known, r, heard, errors, signs, kept) if r.name in ran else
            {"resource": r.name, "ok": False, "state": notes.current(project, r, known)["state"], "did_not_start": True,
             **({"errors": [_error(e) for e in mine][:6]} if (mine := _mine(errors, r, known)) else {})} for r in wanted]
    out.update({"ok": all(r["ok"] for r in rows), "resources": rows, **({"signs": signs} if signs else {}), **_old(old), "players": heard.players,
                "client_log": str(heard.file) if heard.file else "no game of this PC joined this test yet"})
    if not process.state(server)["running"]:
        out["server"] = "the test server does not run any more"
    left = [q for i, q in (kept.get("asked") or {}).items() if i not in heard.answers]
    if left:
        out["not_answered"] = left
    bad = not all(r["ok"] for r in rows)
    return {**out, "a_local_test_cannot_show": list(room.LOCAL_ONLY), "next": redo if bad or left or said else again(project)}


def _mine(errors: list[dict], res: Resource, known: dict) -> list[dict]:
    """The errors that concern a resource: its own, those of what it needs, and those nobody can place."""
    return [e for e in errors if logs.whose(e) in ("", *room.closure([res], known))]


def _changed_with(j: Job, wanted: list[Resource], names: list[str], before: dict) -> list[str]:
    """The resources whose errors say something about this change: the wanted ones, and what they need when that is changed, too. An error that
    a library always had is named and proves nothing."""
    other, git = set(j.change.files), what.git_folder(j.project)
    if j.named and git:
        other |= set(what.changed(j.project, j.change.since if j.change.since != "the last commit" else "").files)
    marks = before.get("loaded_as") or {}
    other |= {n for n in names if n in marks and marks[n] != notes.mark(j.known[n])}
    if not git and set(before.get("testing") or ()) & {r.name for r in wanted}:     # nobody else knows what was changed for this test before
        other |= set(before.get("counts") or ())
    return [n for n in names if n in other or n in {r.name for r in wanted}]


def _result(project: Path, known: dict, res: Resource, heard: hearing.Heard, errors: list, signs: list, kept: dict) -> dict:
    mine, server = _mine(errors, res, known), Path(kept["server"])
    answers = [a for a in heard.answers.values() if a["resource"] == res.name]
    open_ = [i for i, a in asked_of(kept, res).items() if i not in heard.answers]
    probe = _probed(server, res.name, kept.get("began", 0))
    no = [a["asked"] for a in answers if a["answer"] == "no"] + probe.get("failed", [])
    failed = bool(mine or no or signs)
    seen = bool(answers or probe.get("person")) and not open_
    proofs = {"server": "failed" if mine else "ok", "game log": "failed" if signs else "ok", **({"person": "failed" if no else "ok"} if answers or probe.get("person") else {}), **({MEASURED: "failed" if probe["failed"] else "ok"} if probe else {})}
    row = notes.write(project, res, known, "seen by a person" if seen and not failed else "ran on a server", proofs=proofs,
                      answers=answers, run=kept.get("run"), said=[s for s in heard.said if s.get("resource", res.name) == res.name], two_players=heard.players > 1, game_build=heard.build, server_build=process.state(server).get("build"))
    return {"resource": res.name, "ok": not failed, "state": row["state"], **({"no": no} if no else {}), **({"yes": len([a for a in answers if a["answer"] == "yes"])} if answers else {}),
            **({"errors": [_error(e) for e in mine][:6]} if mine else {})}


def asked_of(kept: dict, res: Resource) -> dict:
    """The questions that belong to this resource; their id is made of its name and the text."""
    return {i: q for i, q in (kept.get("asked") or {}).items() if i == f"{zlib.crc32(f'{res.name} {q}'.encode()):08x}"}


def _probed(server: Path, name: str, began: float) -> dict:
    """What `probe run` measured and asked on this server since the test began."""
    file = server / ".fivemforge" / "probe" / f"{name}.json"
    if not file.is_file() or file.stat().st_mtime < began:
        return {}
    try:
        got = json.loads(read_text(file))
    except ValueError:
        return {}
    steps = [s for s in got.get("steps", []) if isinstance(s, dict)]
    bad = [f"{s.get('name')}: {s.get('step')}" for s in steps if not s.get("ok")]
    return {"failed": bad if got.get("finished") else [*bad, got.get("reason") or "the probe did not finish"], "person": any(str(s.get("step")).startswith("person:") for s in steps)}


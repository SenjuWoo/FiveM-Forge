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

from ..resources import Resource, is_resource
from ..server import artifacts, cfg, devcopy, logs, looked, process, quote, startup
from ..util import ForgeError, clip, load_json, read_text, short
from . import notes, room, what

ANSWER = re.compile(r"PREFLIGHT\|([^|\r\n]*)\|([^|\r\n]*)\|([^|\r\n]*)")
SIGNS = (
    ("a pool of the game ran full", re.compile(r"Pool Full|pool is full", re.I)),
    ("the connection timed out", re.compile(r"\btimed out\b", re.I)),
    ("the game crashed", re.compile(r"\bcrashed\b|unhandled exception|dump was written", re.I)),
)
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
    if not wanted:
        return {"ok": True, "note": "nothing to test"}
    server, names = room.folder(j.project, into), room.closure(wanted, j.known)
    before, running = notes.read(j.project), server.is_dir() and process.state(server)["running"]
    if running and room.needs_new_start([r.name for r in wanted], names, j.known, before):
        process.stop(server)                # everything from the beginning, in its order
        running = False
    same = j.named + "".join(f" {flag} \"{x.replace(chr(34), chr(39))}\"" for flag, rows in (("--ask", ask), ("--run", commands), ("--at", [at] if at else [])) for x in rows)
    redo = again(j.project, "start", same)
    port = room.port_of(server) if running else port or room.free_port()
    questions = _questions(j, wanted, ask)
    log = room.log_so_far(server)
    made = room.make(j.project, server, names, [r.name for r in wanted], port, {"ask": questions, **_scene(wanted, commands, at)})
    if other := room.same(wanted, server):
        raise ForgeError(f"the copy of {', '.join(other)} is not what the project holds", "an encrypted resource or a file another program holds open; "
                         "close that program and start again", next=redo)
    notes.remember(j.project, loaded_as={n: notes.mark(j.known[n]) for n in names}, began=time.time(), log=log, started_as=same, testing={r.name: notes.mark(r) for r in wanted}, asked={q["id"]: q["text"] for q in questions})
    still_on = running and any(n.part == "asset" for r in wanted for n in j.needs[r.name])
    out = {"ok": True, "server": str(server), "testing": [r.name for r in wanted], "with": [n for n in names if n not in {r.name for r in wanted}],
           **({"warnings": made["warnings"]} if made.get("warnings") else {})}
    if cfg.licence(cfg.parse(server))["state"] != "set":
        return {**out, "phase": "waits for the licence key", "do": [f"a person creates a free key at {process.KEY_PAGE}",
                f"and writes it into {server / 'secrets.cfg'}: sv_licenseKey \"cfxk_...\". Never into a chat, and not the one of the live server"],
                "next": redo}
    out.update(room.need_database(server, names))
    seen = room.up(server, [r.name for r in wanted], wait)
    errors = room.about(seen["problems"], [r.name for r in wanted])
    if not seen["ready"]:
        if seen["phase"] != "starting":
            room.stop(j.project)
        return {**out, "ok": False, "phase": seen["phase"], "reason": seen["reason"] or "it did not get ready", **({"fix": seen["fix"]} if seen["fix"] else {}),
                "errors": [_error(e) for e in errors][:8], "next": f"fivemforge server logs {quote(server)}"}
    for r in wanted:
        mine = [e for e in errors if logs.whose(e) in ("", r.name)]
        if r.name in seen["started"]:
            notes.write(j.project, r, j.known, "ran on a server", proofs={"server": "failed" if mine else "ok"})
    idle = [r.name for r in wanted if r.name not in seen["started"]]
    return {**out, "ok": not errors and not idle, "phase": "ready", **({"errors": [_error(e) for e in errors][:8]} if errors else {}),
            **({"did_not_start": idle} if idle else {}), **_for_the_person(j, wanted, server, questions, still_on)}


def _error(e: dict) -> dict:
    return {k: e[k] for k in ("text", "source", "means", "fix") if e.get(k)}


def _for_the_person(j: Job, wanted: list[Resource], server: Path, questions: list[dict], still_on: bool) -> dict:
    levels = {j.levels[r.name] for r in wanted}
    if not levels & {"game", "players"} and not questions:
        return {"next": again(j.project, "read")}
    assets = [r for r in wanted if any(n.part == "asset" for n in j.needs[r.name])]
    do = [room.join_line(server) + ("; a game that is still connected leaves and joins again, or it keeps the old files" if still_on else "")]
    if "players" in levels:
        do.append("two players are needed. On this PC alone: a second game with FiveM.exe -cl2 (Legacy); both have the same identifiers")
    do += [f"then, here: fivemforge probe run {quote(_copy(server, r.name))} --server {quote(server)}  (loads every asset and asks with Y and N)" for r in assets[:5]]
    if questions:
        do.append(f"the game shows {len(questions)} question{'s' * (len(questions) > 1)}: Y is yes, N is no, and after a no there is room to type what is wrong")
    do.append("anything else they want changed: /preflight and the words, there where it is; /preflight alone asks again")
    at = f" --server {quote(server)}"
    return {"do": do, "questions": [q["text"] for q in questions],
            "while_they_play": [f"fivemforge live shot{at} --out shot.jpg", f"fivemforge live errors{at}", f"fivemforge live where{at}"],
            "after_a_change": again(j.project, "start", notes.read(j.project)["started_as"]),
            "a_local_test_cannot_show": list(room.LOCAL_ONLY), "next": again(j.project, "read", " --wait 600" if questions else "")}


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
        mine = [q.removeprefix(f"{r.name}:").strip() for q in ask if q.startswith(f"{r.name}:") or r is wanted[0] and q.partition(":")[0] not in j.known]
        mine += _own(r).get("ask", [])
        if not mine:
            mine = [f"It {n.why}. Does that look and feel right?" for n in j.needs[r.name] if n.part == "feel"]
            mine += [f"It has to do with {n.why.removeprefix('uses ')}. Do both players see the same?" for n in j.needs[r.name] if n.part == "players"]
        if not mine and j.levels[r.name] in ("game", "players") and all(n.part != "asset" for n in j.needs[r.name]):
            mine = ["Does it do what it should?"]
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


def _wait(project: Path, seconds: float) -> None:
    """Until the person has answered everything, a script fails, or the server ends."""
    kept, until = notes.read(project), time.time() + seconds
    server, asked = Path(kept.get("server") or "."), kept.get("asked") or {}
    while asked and time.time() < until and process.state(server)["running"]:
        lines = room.log_of(server, kept)
        if set(asked) <= set(_heard(lines, asked)["answers"]) or room.about(logs.problems(lines, 40), list(kept.get("testing") or ())):
            return
        time.sleep(1)


def read(project: Path, log: str | None = None, wait: float = 0) -> dict:
    _wait(project, wait)
    kept = notes.read(project)
    if not kept.get("testing"):
        raise ForgeError("no test was started for this project", "fivemforge preflight says what needs one", next=again(project))
    server, known, redo = Path(kept["server"]), what.resources_of(project), again(project, "start", kept.get("started_as") or "")
    wanted = [known[n] for n in kept["testing"] if n in known]
    stale = [r.name for r in wanted if notes.mark(r) != kept["testing"][r.name]]
    if stale:
        return {"ok": False, "note": f"{', '.join(stale)} changed since the test began, so its result says nothing about the files as they are now", "next": redo}
    names = [r.name for r in wanted]
    ours = room.log_of(server, kept)
    ran = room.started(names, ours)
    if not ran:
        return {"ok": False, "note": f"the test server has not started {', '.join(names)} since this test began, so nothing is proven", "next": redo}
    game = Path(log) if log else room.client_log(kept.get("began", 0))
    if log and not Path(log).is_file():
        raise ForgeError(f"no file {log}", "the log of the game: %LOCALAPPDATA%/FiveM/FiveM.app/logs/CitizenFX_log_*.log")
    theirs = _this_run(read_text(game).splitlines(), kept.get("run", "")) if game else None
    heard = _heard([*(theirs or []), *ours], kept.get("asked") or {})      # the server has the answers, too: of a game on another PC, or with its log held back
    errors = [*room.about(logs.problems(ours, 40), names), *room.about(logs.problems(theirs or [], 40), names)]
    signs = [{"sign": what_, "line": short(logs.strip(x), 200)} for what_, rx in SIGNS for x in (theirs or []) if rx.search(x)][:6]
    players = max([int(m[3]) for x in ours if (m := ANSWER.search(x)) and m[2] == "players" and m[3].isdigit()], default=0)
    rows = [_result(project, known, r, heard, errors, signs, server, kept, players) if r.name in ran else
            {"resource": r.name, "ok": False, "state": notes.current(project, r, known)["state"], "did_not_start": True,
             **({"errors": [_error(e) for e in mine][:6]} if (mine := [e for e in errors if logs.whose(e) in ("", r.name)]) else {})} for r in wanted]
    out = {"ok": all(r["ok"] for r in rows), **({"said": heard["said"]} if heard["said"] else {}), "resources": rows, **({"signs": signs} if signs else {}), "players": players,
           "client_log": str(game) if theirs is not None else "no game of this PC joined this test yet"}
    left = [kept["asked"][i] for i in kept.get("asked") or {} if i not in heard["answers"]]
    if left:
        out["not_answered"] = left
    bad = next((r for r in rows if not r["ok"]), None)
    return {**out, "a_local_test_cannot_show": list(room.LOCAL_ONLY), "next": redo if bad or left else again(project)}


def _this_run(lines: list[str], token: str) -> list[str] | None:
    """The part of a client log since this test was joined, None when it never was. A game that stays open has the earlier ones in front of it."""
    at = [i for i, x in enumerate(lines) if (m := ANSWER.search(x)) and m[2] == "run" and m[3].split(" ")[0] == token]
    return lines[at[0]:] if at and token else None


def _heard(lines: list[str], asked: dict) -> dict:
    answers, build, said = {}, "", []
    for x in lines:
        if not (m := ANSWER.search(x)):
            continue
        if m[2] == "run":
            build = m[3].partition(" ")[2].strip()
        elif m[2] == "said":
            at, _, words = m[3].partition(" ")
            row = {**({"resource": m[1]} if m[1] != "-" else {}), "text": words.strip(), "at": at}
            said += [row] * (row not in said)
        elif m[2] in asked and m[3].strip() in ("yes", "no"):
            answers[m[2]] = {"resource": m[1], "asked": asked[m[2]], "answer": m[3].strip()}      # the last answer counts
    return {"answers": answers, "build": build, "said": said}


def _result(project: Path, known: dict, res: Resource, heard: dict, errors: list, signs: list, server: Path, kept: dict, players: int) -> dict:
    mine = [e for e in errors if logs.whose(e) in ("", res.name)]
    answers = [a for a in heard["answers"].values() if a["resource"] == res.name]
    open_ = [i for i, a in _asked_of(kept, res, known).items() if i not in heard["answers"]]
    probe = _probed(server, res.name, kept.get("began", 0))
    no = [a["asked"] for a in answers if a["answer"] == "no"] + probe.get("failed", [])
    failed = bool(mine or no or signs)
    seen = bool(answers or probe.get("person")) and not open_
    proofs = {"server": "failed" if mine else "ok", "game log": "failed" if signs else "ok", **({"person": "failed" if no else "ok"} if answers or probe.get("person") else {}), **({MEASURED: "failed" if probe["failed"] else "ok"} if probe else {})}
    row = notes.write(project, res, known, "seen by a person" if seen and not failed else "ran on a server", proofs=proofs,
                      answers=answers, said=[s for s in heard["said"] if s.get("resource", res.name) == res.name], two_players=players > 1, game_build=heard["build"], server_build=process.state(server).get("build"))
    return {"resource": res.name, "ok": not failed, "state": row["state"], **({"no": no} if no else {}), **({"yes": len([a for a in answers if a["answer"] == "yes"])} if answers else {}),
            **({"errors": [_error(e) for e in mine][:6]} if mine else {})}


def _asked_of(kept: dict, res: Resource, known: dict) -> dict:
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


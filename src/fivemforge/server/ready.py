"""`server create --ready`: from an empty folder to a server that only waits for the licence key.

Every step runs the same code as its own command, and says what it did. A step that fails ends the row: the server stays as it is, and the
answer names the step and the command that goes on.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from .. import frameworks
from ..resources import find_resources
from ..registry import COMPONENTS
from ..util import ForgeError, short, which
from . import admins, artifacts, changes, create, database, libraries, live, quote, scan, startup
from .process import KEY_PAGE


FIRST = ("job", "map")      # what a server begins with when nobody names a resource: something to do and somewhere to be
JOB = "mechanic"            # the job of the template; ESX, QBCore and Qbox bring one


def missing(framework: str, edition: str, templates: tuple[str, ...] = ()) -> list[str]:
    """What has to be downloaded first; asked for at once, not step by step."""
    tools = ["sim", *(["rage", "texconv"] if "map" in templates else [])]
    need = [t for t in tools if not COMPONENTS[t].probe().get("ready")]
    need += [s for s in ["libs", *([framework] if framework not in ("none", "own") else [])] if not frameworks.probe(s)["ready"]]
    if framework != "none" and not database.probe()["ready"]:
        need.append("mariadb")
    if not artifacts.probe(edition)["ready"]:
        need.append("fxserver" if edition == "legacy" else "fxserver-enhanced")
    return need


def make(folder: Path, framework: str, edition: str, name: str | None, port: int, resources: list[str], admin: str, like: str | None = None) -> dict:
    """`like`: the folder of the live server, whose game build and pool sizes this one takes."""
    wanted = [_wanted(r) for r in resources or (FIRST if framework != "none" else FIRST[1:])]
    if admin:
        admin = admins.identifier(admin if ":" in admin else f"fivem:{admin}", folder)
    if absent := missing(framework, edition, tuple(t for t, _ in wanted)):
        cmd = "fivemforge setup " + " ".join(absent)
        raise ForgeError(f"not downloaded yet: {', '.join(absent)}", f"{cmd}, then the same line again; nothing was written", next=cmd)
    folder = Path(folder).resolve()
    steps: list[dict] = []
    made = _step(steps, "the server folder", lambda: create.create(folder, framework, edition, name, port, like))
    where = quote(folder)
    rows = [("the database", lambda: _database(folder, made.get("sql", [])))] if framework != "none" else []
    rows += [(f"your resource {n}", lambda t=t, n=n: _resource(folder, t, n, framework)) for t, n in wanted]
    if admin:
        rows.append(("you as an admin", lambda: admins.add(folder, admin)))
    rows += [("the helper forge-live, so that commands can look into the running server", lambda: live.install(folder)),
             ("the project file and the first version in git", lambda: _project(folder, framework)),
             ("reading every file", lambda: _check(folder, edition)),
             ("the real server program reads the folder", lambda: _scan(folder, edition)),
             ("a start without the game, with two players", lambda: _boot(folder, framework))]
    for title, do in rows:
        try:
            _step(steps, title, do)
        except ForgeError as e:
            steps.append({"step": title, "ok": False, "error": short(str(e), 300)})
            return {"ok": False, "server": str(folder), "framework": framework, "steps": steps, "error": f"stopped at: {title}", "fix": e.fix,
                    "next": e.next or f"fivemforge check {where}"}
    return {
        "server": str(folder), "framework": framework, "edition": edition, "steps": steps,
        "a_person_must": f"create a free licence key at {KEY_PAGE} and write it between the quotes of sv_licenseKey in {folder / 'secrets.cfg'}. Never into a chat",
        "next": f"fivemforge dev {where}", "then": f"in the game press F8 and type: connect 127.0.0.1:{port}",
        **({} if admin else {"admin": f"join once, then: fivemforge server admin add 1 --server {where}"}),
        "not_checked": "nothing was started with a licence key, and nobody has been in the game yet",
    }


def _wanted(text: str) -> tuple[str, str]:
    template, _, name = text.partition(":")
    from ..scaffold import kinds
    if template not in kinds():
        raise ForgeError(f"there is no template {template!r}", "--resource shop:myshop: a template, a colon, the name. Templates: " + ", ".join(sorted(kinds())),
                         next="fivemforge new --list")
    if name and not re.fullmatch(r"[a-z][\w-]{1,40}", name):
        raise ForgeError(f"{name!r} is no name for a resource", "small letters, digits, _ and -, for example shop:my_shop")
    return template, name or f"my_{template.replace('-', '_')}"


def _step(steps: list[dict], title: str, do) -> dict:
    began = time.monotonic()
    out = do() or {}
    steps.append({"step": title, "ok": True, **({"is": out["is"]} if out.get("is") else {}), "seconds": round(time.monotonic() - began, 1)})
    return out


def _database(folder: Path, sql: list[str]) -> dict:
    started = database.start(folder)
    if sql:
        database.load(folder, [folder / f for f in sql])
    tables = len(database.query(folder, "SHOW TABLES", 1000).get("rows", []))
    return {"is": f"MariaDB on 127.0.0.1:{started.get('port', '')} with {tables} tables; its password stands in secrets.cfg"}


def _resource(folder: Path, template: str, name: str, framework: str) -> dict:
    from .. import cli
    out = cli.answer(["new", template, name, "--in", str(folder / "resources/[local]"), *(_job(folder, framework) if template == "job" else [])])
    if template == "map":
        built = cli.answer(["map", "build", str(Path(out["path"]) / "map.json"), "--out", out["path"]])
        at = built["ymaps"][0]["centre"]
        return {"is": f"{quote(Path(out['path']).relative_to(folder))}, a map with {built['entities']} things at {at[0]:.0f} {at[1]:.0f}; its places stand in map.json"}
    needs = [n for r in find_resources(Path(out["path"])) for n in startup.declared(r) if n in libraries.LIBRARIES]
    added = libraries.add(folder, needs)["added"] if needs else {}
    tested = cli.answer(["test", out["path"], *_with(framework)])
    if not tested.get("ok", True):
        raise ForgeError(f"the tests of {name} fail on this server", "read what they say", next=f"fivemforge test {quote(out['path'])}")
    return {"is": f"{quote(Path(out['path']).relative_to(folder))}, its {tested.get('passed', 0)} tests pass" + (f"; added for it: {', '.join(added)}" if added else "")}


def _job(folder: Path, framework: str) -> list[str]:
    """The options of a job resource. ox_core starts without any job, so the one it needs is made."""
    from .. import cli
    if framework == "own":
        return ["--set", "job=police"]      # the group a core made by the forge begins with
    if framework == "ox":
        row = cli.answer(["add", "job", JOB, "--server", str(folder), "--grades", "Trainee:50,Mechanic:80,Boss:150:boss"])
        database.load(folder, [Path(row["file"])])
    return []


def _with(framework: str) -> list[str]:
    return ["--framework", framework] if framework not in ("none", "own") else []


def _project(folder: Path, framework: str) -> dict:
    from .. import project

    inside = ""
    if git := which("git"):
        try:
            inside = changes.git(folder, "rev-parse", "--show-toplevel").decode().strip()
        except ForgeError:
            changes.git(folder, "init", "-q")   # before the paper: it says how this folder gets uploaded
    project.init(folder, f"A new server with {create.TITLE[framework]}, made for development on one PC.")
    if not git:
        return {"is": "FORGE.md; git is not installed, so nothing can be undone by it"}
    if inside:
        return {"is": f"FORGE.md; the folder lies in the repository {inside}, so no new one was made"}
    from .deploys import WHO, _identity
    changes.git(folder, "add", "-A", timeout=600)
    changes.git(folder, "commit", "-q", "-m", "A new server", timeout=600, env=WHO if _identity(folder) else None)
    return {"is": "FORGE.md and one commit; secrets.cfg is in none"}


def _check(folder: Path, edition: str) -> dict:
    from .. import cli
    out = cli.answer(["check", str(folder), "--edition", edition])
    if out["errors"]:
        raise ForgeError(f"{out['errors']} errors", "read them", next=f"fivemforge check {quote(folder)} --edition {edition}")
    helper = sum(f["message"].startswith(f"{live.NAME} may run") for f in out["findings"])     # meant so: it listens on this PC only
    left = out["warnings"] - helper
    return {"is": "no errors" + (f", {left} warnings: fivemforge check {quote(folder)}" if left else ", no warnings")}


def _scan(folder: Path, edition: str) -> dict:
    out = scan.scan(folder, edition)
    if wrong := [f for f in out["findings"] if f["level"] == "error"]:
        raise ForgeError(f"it complains: {short(str(wrong[0].get('message')), 200)}", "read all of it", next=f"fivemforge server scan {quote(folder)}")
    return {"is": "it finds every resource and complains about none"}


def _boot(folder: Path, framework: str) -> dict:
    from .. import cli
    out = cli.answer(["boot", str(folder), "--players", "2", "--seconds", "5", *_with(framework)])
    if not out.get("ok", True):
        raise ForgeError("scripts report errors", "read them", next=f"fivemforge boot {quote(folder)}")
    return {"is": f"{len(out.get('started') or []) or 'all'} resources run, no error"}

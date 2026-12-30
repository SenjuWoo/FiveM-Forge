"""`fivemforge dev` from the command line: get the server ready, start the watcher, wait for its next answer, end it."""
from __future__ import annotations

import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

from ..server import cfg, database, live, locate_server, process, quote, startup, trial
from ..util import NO_WINDOW, PKG, ForgeError, dumps, load_json, save_json, write_text
from . import cycle, doors, watcher

ROOM = 7000     # bytes of an answer


def where(target: str | None, resource: str = "") -> tuple[Path, str]:
    """(server folder, resource) for what somebody types: a server, a resource in it, or nothing."""
    if target and not (Path(target) / "server.cfg").is_file() and (server := startup.server_of(Path(target))):
        inside = Path(target).resolve()
        home = next((d for d in (inside, *inside.parents) if (d / "fxmanifest.lua").is_file()), None)
        return server, resource or (home.name if home else "")
    if not target:
        here = startup.server_of(Path.cwd())
        return (here or locate_server(None)), resource
    return locate_server(target), resource


def running(server: Path) -> dict:
    """state.json, when the process that wrote it is still there."""
    try:
        s = load_json(server / ".fivemforge" / "dev" / "state.json")
    except (OSError, ValueError):
        return {}
    return s if s.get("born") and process.born(s.get("pid", 0)) == s["born"] else {}


def project(target: str | None) -> Path:
    """The folder of a project for a server at a hoster: it needs no server.cfg."""
    folder = Path(target or ".").resolve()
    if not folder.is_dir():
        raise ForgeError(f"no such folder: {target}", "give the folder of the project, the one under git")
    return folder


def start_hosted(repo: Path, host: str = "", resource: str = "", build: bool = False, window: bool = False, test_dir: str | None = None, base: str = "") -> dict:
    """Watch the project here, try it on the server there."""
    from ..server import hosted
    at = hosted.place(repo, host, base=base, test_dir=test_dir)
    repo = at.repo
    if resource:
        names = {n for n in cycle.names_in(repo)}
        if resource not in names:
            raise ForgeError(f"no resource {resource!r} in {repo}", "the name of its folder: " + ", ".join(sorted(names)[:20]))
    if running(repo):
        stop(repo)
    launch = {"server": str(repo), "host": at.cfg["name"] or at.cfg["target"], "resource": resource, "build": build, "test": test_dir, "base": at.base}
    if window:
        return _in_this_window(repo, launch)
    s = _launch(repo, launch, 60)
    return {**_state(repo, s), "server": at.name or str(test_dir), "project": str(repo),
            "now": "change a file and save it: it goes to the server, the resource restarts there, and `dev wait` tells what came of it",
            "for_a_try_only": "nothing of it is an upload: `dev stop` gives the server its own files back. Players on it see what you try",
            "next": f"fivemforge dev wait --server {quote(repo)}"}


def _in_this_window(repo: Path, launch: dict) -> dict:
    """For a login with a password: sftp asks for it here, and the session stays in this window until `dev stop` or Ctrl+C."""
    _clean(repo)
    w = watcher.Watcher(repo, launch["resource"], launch["build"], watcher.door_for(repo, launch))
    try:
        w.run()
    except KeyboardInterrupt:
        pass
    return {"watching": False, **_ended(repo)}


def _launch(server: Path, launch: dict, seconds: float) -> dict:
    """The watcher in the background; its state once it is up."""
    folder = _clean(server)
    _spawn(server, launch)
    s = _until(lambda: running(server) or (folder / "failed.json").exists() or (folder / "watcher.err").exists(), seconds)
    if isinstance(s, dict) and s:
        return s
    failed = load_json(folder / "failed.json") if (folder / "failed.json").is_file() else None
    if failed:
        if "denied" in failed["error"].lower():
            raise ForgeError("this login wants a password, and nobody can type one into a program in the background",
                             "a person runs the next line in a terminal, types the password there and leaves the window open. `dev wait` then works from anywhere",
                             next=f"fivemforge dev --host {launch['host']} --window --server {quote(server)}", waiting_for="person")
        raise ForgeError(failed["error"], failed["fix"], next=failed["next"])
    why = (folder / "watcher.err").read_text(encoding="utf-8", errors="replace")[-1500:] if (folder / "watcher.err").is_file() else "it said nothing"
    raise ForgeError(f"the watcher did not start: {why}", "report it with this text", code=3)


def _clean(server: Path) -> Path:
    folder = watcher.folder(server)
    for name in ("stop", "ask.json", "seen.json", "watcher.err", "state.json", "failed.json", "end.json"):
        (folder / name).unlink(missing_ok=True)
    return folder


def start(server: Path, resource: str = "", build: bool = False) -> dict:
    if resource:
        cycle.Scene.of(server, None).resources()    # a broken .fivemforge.json shows now, not in the background
        _known(server, resource)
    if missing := _waits_for_a_person(server):
        return missing
    done = _ready(server)
    old = running(server)
    if old and old.get("watches") == (resource or "all resources") and not build:
        return {**_state(server, old), "note": "it was already watching", **done, "next": f"fivemforge dev wait --server {quote(server)}"}
    if old:
        stop(server)
    s = _launch(server, {"server": str(server), "resource": resource, "build": build}, 15)
    port = cfg.endpoints(cfg.parse(server))["tcp"][0][1]
    return {**_state(server, s), **done, "in_the_game": f"F8, then: connect 127.0.0.1:{port}",
            "now": "change a file and save it: the resource restarts by itself, and `dev wait` tells what came of it",
            "next": f"fivemforge dev wait --server {quote(server)}"}


def _known(server: Path, resource: str) -> None:
    names = sorted(r.name for r in cycle.Scene.of(server, None).resources())
    if resource not in names:
        raise ForgeError(f"no resource {resource!r} in {server / 'resources'}", "the name of its folder: " + ", ".join(names[:20]), next=f"fivemforge dev {quote(server)}")


def _waits_for_a_person(server: Path) -> dict:
    """The licence key is the one thing only a person can do."""
    if process.state(server)["running"]:
        return {}
    try:
        process.need_key(server, cfg.parse(server))
    except ForgeError as e:
        return {"ok": False, "waiting_for": "person", "error": str(e), "fix": e.fix, **e.extra, "does": "nothing was started yet",
                "without_a_key": f"fivemforge boot {quote(server)}", "next": f"fivemforge dev {quote(server)}"}
    return {}


def _newest(server: Path) -> bool:
    """forge-live is there, in the version this forge brings."""
    dest = live.folder(server)
    return live.installed(server) and all((dest / p.relative_to(live.SOURCE)).is_file() and (dest / p.relative_to(live.SOURCE)).read_bytes() == p.read_bytes()
                                          for p in live.SOURCE.rglob("*") if p.is_file())


def _ready(server: Path) -> dict:
    """The database, the forge's resource and the server run; says what had to be done for it."""
    done = []
    if (server / "mariadb").is_dir() and not database._running(server):
        database.start(server)
        done.append("the database was started")
    if not _newest(server):
        was_up = process.state(server)["running"]
        live.install(server)
        done.append(f"{live.NAME} was put into resources/[dev]; `fivemforge live remove` takes it out")
        if was_up and not _answers(server):
            process.stop(server)
            done.append("the server was restarted for it")
    if not process.state(server)["running"] and not _answers(server):
        begun = process.start(server)
        if not begun.get("ok", True):
            raise ForgeError(f"the server did not start: {begun.get('reason') or begun.get('note') or begun.get('phase')}", str(begun.get("fix") or "read its log"),
                             next=begun.get("next") or f"fivemforge server logs {quote(server)}")
        done.append(f"the server was started on port {begun.get('port')}")
        if (found := begun.get("problems")) and found["errors"]:
            done.append(f"{found['errors']} errors while it started: fivemforge server logs {quote(server)}")
    return {"done": done} if done else {}


def _answers(server: Path) -> bool:
    """A server somebody started without the forge is as good, when forge-live runs in it."""
    try:
        live.call(server, "status", timeout=5)
        return True
    except ForgeError:
        return False


def _spawn(server: Path, launch: dict) -> None:
    code = f"import sys; sys.path = [{str(PKG.parent)!r}, *filter(None, sys.path)]; from fivemforge.dev.watcher import main; main()"
    flags = {"creationflags": NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    with open(watcher.folder(server) / "watcher.out", "wb") as out:
        kw = {"cwd": str(watcher.folder(server)), "env": dict(os.environ, PYTHONUTF8="1"), "stdin": subprocess.PIPE, "stdout": subprocess.DEVNULL, "stderr": out}
        try:  # outlive a host that ends its whole job when the command returns
            p = subprocess.Popen([sys.executable, "-c", code], **kw, **({"creationflags": flags["creationflags"] | 0x01000000} if os.name == "nt" else flags))
        except OSError:
            p = subprocess.Popen([sys.executable, "-c", code], **kw, **flags)
    p.stdin.write(json.dumps(launch).encode("utf-8"))
    p.stdin.close()
    p.returncode = 0    # it goes on without us


def _until(ask, seconds: float, pace: float = 0.1):
    end = time.monotonic() + seconds
    while not (got := ask()) and time.monotonic() < end:
        time.sleep(pace)
    return got


# ---- asking -------------------------------------------------------------------------------------------------


def _events(server: Path) -> list[dict]:
    try:
        rows = (server / ".fivemforge" / "dev" / "events.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for row in rows:
        try:
            out.append(json.loads(row))
        except ValueError:      # it is being written
            break
    return out


def _need(server: Path) -> dict:
    s = running(server)
    if not s:
        if trial.read(server):
            raise ForgeError("the watching ended, and what it tried still lies on the server", "this gives the server its own files back", next=f"fivemforge dev stop --server {quote(server)}")
        raise ForgeError("nothing is being watched", "start it first; it goes on in the background", next=f"fivemforge dev {quote(server)}")
    return s


def wait(server: Path, seconds: float = 30) -> dict:
    """The next answer nobody read yet. Several: the newest whole, the others in one line each."""
    _need(server)
    marks = watcher.folder(server) / "seen.json"
    try:
        seen = int(load_json(marks)["event"])
    except (OSError, ValueError, KeyError, TypeError):
        seen = 0
    end = time.monotonic() + max(1.0, min(seconds, 600))
    time.sleep(2 * watcher.LOOK)        # a file saved a moment ago has been noticed by then
    while True:
        s = running(server)
        new = [e for e in _events(server) if e["event"] > seen]
        if new and not s.get("busy"):
            break
        if not s or time.monotonic() > end:
            break
        time.sleep(0.1)
    if not new:
        if not s:
            raise ForgeError("the watcher has ended", "the server was gone for ten minutes, or somebody stopped it", next=f"fivemforge dev {quote(server)}")
        return {"ok": True, "changed": [], "note": f"nothing changed in {round(seconds)} s" if not s.get("busy") else "it is still at work",
                "next": f"fivemforge dev wait --server {quote(server)}"}
    save_json(marks, {"event": new[-1]["event"]})
    return _told(server, new)


def _told(server: Path, new: list[dict]) -> dict:
    last = {e["resource"]: e for e in new}      # what a resource says now, not what it said three saves ago
    broken = [e for e in last.values() if not e["ok"]]
    main = broken[-1] if broken else new[-1]
    others = [watcher.line(e) for e in new if e is not main]
    out = {**{k: v for k, v in main.items() if k not in ("ask",)}, "ok": not broken}
    if others:
        out["also"] = others[-8:]
    if out["errors"]:
        out["then"] = "repair it and save: the next round starts by itself"
    out.setdefault("next", f"fivemforge dev wait --server {quote(server)}")
    while len(dumps(out).encode()) > ROOM and out["errors"][1:]:
        out["errors"].pop()
        out["more_errors"] = out.get("more_errors", 0) + 1
    return out


def once(server: Path, resource: str) -> dict:
    """One round now. A watcher does it when there is one: two at a time would read each other's errors."""
    if not (server / "server.cfg").is_file():
        _need(server)
    if s := running(server):
        folder, id = watcher.folder(server), secrets.token_hex(4)
        first = s.get("event", 0)
        save_json(folder / "ask.json", {"id": id, "resource": resource})
        got = _until(lambda: next((e for e in _events(server) if e["event"] > first and (e.get("ask") == id or e["errors"] and e["errors"][0]["side"] == "dev")), None), 60)
        if not got:
            why = folder / "watcher.err"
            said = {"said": why.read_text(encoding="utf-8", errors="replace")[-600:]} if why.is_file() else {}
            raise ForgeError("the watcher did not answer" if running(server) else "the watcher has ended", "end it and start it again",
                             next=f"fivemforge dev stop {quote(server)}", **said)
        return _told(server, [got])
    if not _answers(server):
        raise ForgeError(f"no server with {live.NAME} answers", "`fivemforge dev` starts it, with everything it needs", next=f"fivemforge dev {quote(server)}")
    out = watcher.once(cycle.Scene.of(server, doors.Local(server)), resource)
    out.setdefault("next", f"fivemforge dev once {out['resource']} --server {quote(server)}" if out["errors"] else f"fivemforge dev {quote(server)}")
    return out


def _state(server: Path, s: dict) -> dict:
    return {"watching": True, "server": str(server), "watches": s["watches"], "files": s["files"], "log": str(watcher.folder(server) / "dev.log"),
            **({"waits_for_empty": s["waits_for_empty"]} if s.get("waits_for_empty") else {})}


def status(server: Path) -> dict:
    s = running(server)
    last = [watcher.line(e) for e in _events(server)[-10:]]
    if not s:
        return {"watching": False, "server": str(server), **({"last": last} if last else {}), "next": f"fivemforge dev {quote(server)}"}
    return {**_state(server, s), "last": last, "next": f"fivemforge dev wait --server {quote(server)}"}


def stop(server: Path) -> dict:
    s, tried = running(server), trial.read(server)
    if s:
        write_text(watcher.folder(server) / "stop", "")
        if not _until(lambda: not running(server), 90 if tried else 8):
            process.kill_tree(s["pid"], s["born"])
        (watcher.folder(server) / "stop").unlink(missing_ok=True)
    if trial.read(server):      # nobody took it back: the PC or the watcher died on the way
        from .host import end
        from ..server.mailbox import MailboxSession
        at = trial.place_of(server)
        with MailboxSession(at.cfg["target"], base=at.base, port=at.cfg["port"], test_dir=at.test_dir, repo=at.repo, connection=at.name) as session:
            return {"watching": False, **end(at, session)}
    if tried:
        return {"watching": False, **_ended(server)}
    if not s:
        return {"watching": False, "note": "nothing was being watched"}
    if s.get("hosted"):
        return {"watching": False, "note": "nothing was changed on the server"}
    return {"watching": False, "note": "the server goes on running", "next": f"fivemforge server stop {quote(server)}"}


def _ended(server: Path) -> dict:
    """What the watcher wrote when it took the try back."""
    try:
        return load_json(watcher.folder(server) / "end.json")
    except (OSError, ValueError):
        return {"note": "nothing was changed on the server"}

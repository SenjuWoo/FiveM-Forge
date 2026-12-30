"""The process in the background of `fivemforge dev`: it looks at the files three times a second and does a round after every save.

What it knows lies in <server>/.fivemforge/dev/:
  state.json     who it is, and whether it is busy              (written by the watcher)
  events.jsonl   one answer of cycle.py per line, numbered      (written by the watcher)
  dev.log        the same for people: one line per event        (written by the watcher)
  ask.json       {"id", "resource"}: a round somebody asked for (written by `dev once`)
  stop           end now                                        (written by `dev stop`)
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from pathlib import Path

from ..server import process, state_dir
from ..util import ForgeError, load_json, save_json, short
from . import cycle, doors, files as fs

TRIES = 20          # looks in a row that may fail because a file is locked, before the watcher gives up
LOOK = 0.3          # seconds between two looks at the files
SETTLE = 0.4        # a save is over when nothing changed for so long: editors write a file in steps
GONE = 600          # seconds without a server until it ends
KEEP = 400          # events in the file


def folder(server: Path) -> Path:
    d = state_dir(server) / "dev"
    d.mkdir(exist_ok=True)
    return d


class Watcher:
    def __init__(self, server: Path, resource: str = "", build: bool = False, door=None):
        self.server, self.only = Path(server).resolve(), resource
        self.at = folder(self.server)
        self.door = door or doors.Local(self.server)
        self.scene = cycle.Scene.of(self.server, self.door, build)
        self.left_out = tuple(_left_out(self.server))
        self.seen = self.files()
        self.pending: dict[str, str] = {}       # what changed since the last round
        self.held: set[str] = set()             # resources that wait until nobody is in the game
        self.told: set[str] = set()             # errors of a running resource that were reported
        self.own: dict[str, list[float]] = {}   # when a file changed right after the start of its resource
        self.restarted: dict[str, float] = {}
        self.number = self.locked = 0
        self.busy = False
        self.listened = 0.0
        self.last_up = time.time()
        self.changed_at = 0.0
        self.since = time.time()
        self.events = self.at / "events.jsonl"
        self.events.write_text("", encoding="utf-8")
        self.write()

    def files(self) -> dict:
        return fs.snapshot(self.server, self.left_out, self.scene.root)

    # ---- what others read -------------------------------------------------------------------------------------

    def write(self, **more) -> None:
        save_json(self.at / "state.json", {"pid": os.getpid(), "born": process.born(os.getpid()), "since": self.since, "busy": self.busy, "event": self.number,
                                           "watches": self.only or "all resources", "hosted": self.door.stays_up, "files": len(self.seen), "waits_for_empty": sorted(self.held), **more})

    def tell(self, event: dict) -> None:
        self.number += 1
        event = {"event": self.number, "time": time.strftime("%H:%M:%S"), **event}
        if self.number % KEEP == 0:
            kept = self.events.read_text(encoding="utf-8").splitlines()[-50:]
            self.events.write_text("\n".join(kept) + "\n", encoding="utf-8")
        with open(self.events, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        with open(self.at / "dev.log", "a", encoding="utf-8", newline="\n") as f:
            f.write(line(event) + "\n")

    # ---- the loop ---------------------------------------------------------------------------------------------

    def run(self) -> None:
        try:
            while not (self.at / "stop").exists() and (self.door.stays_up or time.time() - self.last_up < GONE):
                started = time.monotonic()
                self.step()
                time.sleep(max(LOOK, 2 * (time.monotonic() - started)) if not self.pending else LOOK / 3)
        finally:
            try:
                last = self.door.close()
            except ForgeError as e:
                last = {"ok": False, "error": str(e), "fix": e.fix, "next": e.next}
            save_json(self.at / "end.json", last)
            self.write(ended=time.time())

    def step(self) -> None:
        """One look. A round follows when something changed and the saving is over."""
        if self.look():
            return
        waiting = dict(self.pending)
        try:
            if self.pending:
                self.round()
            elif (self.at / "ask.json").exists():
                self.asked()
            elif time.time() - self.listened > self.door.listens:
                self.listen()
            self.locked = 0
        except OSError:             # an editor, a virus scanner or `dev wait` holds a file for a moment: the same again at the next look
            self.locked += 1
            if self.locked > TRIES:
                raise
            self.pending = {**waiting, **self.pending}
        except ForgeError as e:
            self.tell({"ok": False, "resource": "", "changed": [], "action": "none", "errors": [{"side": "dev", "text": str(e), "fix": e.fix}], **({"next": e.next} if e.next else {})})
        finally:
            if self.busy and not self.pending:
                self.busy = False
                self.write()

    def look(self) -> bool:
        """Whether files are still changing."""
        now = self.files()
        rows = self._mine(fs.compare(self.seen, now), now)
        before, self.seen = self.seen, now
        if rows:
            for path, how in rows.items():
                self.pending[path] = _together(self.pending.get(path), how, path in before)
            self.changed_at = time.monotonic()
            if not self.busy:
                self.busy = True
                self.write()
        return bool(self.pending) and time.monotonic() - self.changed_at < SETTLE

    def _mine(self, rows: dict[str, str], now: dict) -> dict[str, str]:
        out = {}
        for path, how in rows.items():
            home = fs.home_of(path, now, self.seen)
            name = home.rsplit("/", 1)[-1]
            if self.only and home and name != self.only:
                continue
            if how == "changed" and not path.endswith(fs.CODE) and self._writes_itself(path, name):
                continue
            out[path] = how
        return out

    def _writes_itself(self, path: str, name: str) -> bool:
        """A file that changes within two seconds after every start of its resource is written by it: a restart for it would never end."""
        if time.time() - self.restarted.get(name, 0) > 2:
            if len(self.own.get(path, ())) < 3:
                self.own.pop(path, None)
            return path in self.own
        times = self.own.setdefault(path, [])
        times.append(time.time())
        if len(times) == 3:
            self.busy = True
            self.tell({"ok": True, "resource": name, "changed": [path], "action": "none", "errors": [],
                       "note": f"{path} changes with every start of {name}: the resource writes it itself, so it is not watched any more"})
        return len(times) >= 3

    def round(self) -> None:
        rows, self.pending = self.pending, {}
        if not self.up():
            self.tell({"ok": False, "resource": "", "changed": sorted(rows)[:8], "action": "none", "errors": [], **self.door.down()})
            return
        self.listen()
        before = {p: (0, 0) for p in [*self.seen, *[p for p, how in rows.items() if how == "gone"]]}
        for event in cycle.rounds(self.scene, fs.by_resource(rows, before, self.seen)):
            self.after(event)

    def after(self, event: dict) -> None:
        name = event["resource"]
        for n in (name, *event.get("restarted_too", ())):
            if event["action"] in ("restarted", "started"):
                self.restarted[n] = time.time()
        self.told = {t for t in self.told if f" {name}/" not in t}
        if event.get("needs") in ("leave", "reconnect") and event["action"] == "none":
            self.held.add(name)
            event["note"] += ". It restarts by itself as soon as nobody is in the game"
        else:
            self.held.discard(name)
        self.tell(event)

    def asked(self) -> None:
        ask = load_json(self.at / "ask.json")
        (self.at / "ask.json").unlink(missing_ok=True)
        self.after({**self.once(str(ask.get("resource") or "")), "ask": ask.get("id")})

    def once(self, name: str) -> dict:
        self.busy = True
        self.write()
        return once(self.scene, name)

    def up(self) -> bool:
        if self.door.up():
            self.last_up = time.time()
            return True
        return False

    def listen(self) -> None:
        """Errors of the running resources between two rounds: those a click in the game brings to light."""
        self.listened = time.time()
        if not self.up():
            return
        players = self.door.state()["players"]
        server, game = self.door.said()
        rows = cycle.errors_in(self.scene, server, "server") + cycle.errors_in(self.scene, game, "client")
        new = [e for e in rows if self._key(e) not in self.told]
        for e in new:
            self.told.add(self._key(e))
        if new:
            names = {e["at"].split("/")[0] for e in new if e.get("at")}
            self.tell({"ok": False, "resource": names.pop() if len(names) == 1 else "", "changed": [], "action": "none", "errors": new[:6], "note": "while it ran"})
        if self.held and not players:
            for name in sorted(self.held):
                self.after(self.once(name))

    @staticmethod
    def _key(e: dict) -> str:
        return f"{e['side']} {e.get('at') or e['text']}"


def once(scene: cycle.Scene, name: str) -> dict:
    """A round for one resource, whatever changed."""
    everything = scene.resources()
    res = next((r for r in everything if r.name.lower() == name.lower()), None)
    if not res:
        raise ForgeError(f"no resource {name!r} below {scene.root}", "the name of its folder: " + short(", ".join(sorted(r.name for r in everything)), 300))
    return cycle.one(scene, res, scene.folder(res), {}, everything)


def _together(first: str | None, then: str, was_there: bool) -> str:
    """Two changes of one file in one save: gone and new again is a change, as many editors save."""
    if first == "gone" and then == "new":
        return "changed"
    if first == "new" and then == "changed":
        return "new"
    return then


def _left_out(server: Path) -> list[str]:
    from ..server import changes
    dirs = changes.profile(server).get("ignore_dirs") or []
    return [d if d.startswith("resources/") else f"resources/{d}" for d in (str(x).strip("/") for x in dirs if isinstance(x, str))]


def line(event: dict) -> str:
    """An event for people."""
    name = event["resource"] or "server"
    what = {"none": "not restarted", "built": "page built"}.get(event["action"], event["action"])
    changed = ", ".join(event["changed"][:3]) + (" ..." if len(event["changed"]) > 3 else "")
    first = event["errors"][0] if event["errors"] else None
    result = f"ERROR {first.get('at', '')} {short(first['text'], 160)}" if first else event.get("note") or "no errors"
    more = f" (+{len(event['errors']) - 1})" if len(event["errors"]) > 1 else ""
    return f"{event['time']}  {name}  {what}{f'  [{changed}]' if changed else ''}  {result}{more}"


def door_for(server: Path, launch: dict, batch: bool = False):
    """`batch`: nobody is there to type a password."""
    if launch.get("host") is None and not launch.get("test"):
        return doors.Local(server)
    from ..server import hosted
    from .host import Host
    return Host(hosted.place(server, launch.get("host") or "", base=launch.get("base") or "", test_dir=launch.get("test")), batch)


def main() -> None:
    launch = json.loads(sys.stdin.buffer.read())
    server = Path(launch["server"])
    try:
        Watcher(server, launch.get("resource") or "", bool(launch.get("build")), door_for(server, launch, batch=True)).run()
    except ForgeError as e:
        save_json(folder(server) / "failed.json", {"error": str(e), "fix": e.fix, "next": e.next})
    except Exception:  # it runs without a window: the reason has to stand somewhere
        (folder(server) / "watcher.err").write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()

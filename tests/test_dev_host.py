"""dev --host: a try on a server at a hoster. A folder of this PC plays the server, over the real SFTP program; a thread answers for forge-mailbox."""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from pathlib import Path
from unittest import mock

from support import Temp, run

from fivemforge.dev import session, watcher
from fivemforge.dev.host import Host
from fivemforge.server import hosted, process, sftp, trial
from fivemforge.util import ForgeError

SHOP = "resources/[local]/shop"


class Bridge(threading.Thread):
    """What forge-mailbox answers, with a resource that runs the bytes that lie in the folder."""

    def __init__(self, root: Path):
        super().__init__(daemon=True)
        self.at, self.root = root / "resources/forge-mailbox", root
        self.reloads, self.lines, self.ended = [], [], threading.Event()

    def answer(self, op: str, args: dict) -> dict:
        if op == "status":
            return {"players": 0, "not_started": [], "spaced_resources": [], "can_refresh": True}
        if op == "console":
            return {"cursor": len(self.lines), "lines": self.lines[args.get("since", 0):]}
        self.reloads.append(args)
        if "boom" in (self.root / SHOP / "server.lua").read_text():
            self.lines += ["[    script:shop] SCRIPT ERROR: @shop/server.lua:1: attempt to call a nil value (global 'boom')"]
        return {"ok": True, "restarted": args["resources"], "states": dict.fromkeys(args["resources"], "started"), "errors": [], "not_started": []}

    def run(self):
        last = None
        while not self.ended.wait(0.02):
            try:
                asked = json.loads((self.at / "request.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if asked["id"] != last:
                last = asked["id"]
                (self.at / "answer.json").write_text(json.dumps({"id": last, "ok": True, "result": self.answer(asked["op"], asked.get("args") or {})}), encoding="utf-8")


class Try(Temp):
    def setUp(self):
        super().setUp()
        try:
            sftp.client()
            sftp.test_server()
        except ForgeError as e:
            self.skipTest(str(e))
        self.repo, self.far = self.dir / "project", self.dir / "server"
        self.save("fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_scripts { '*.lua' }\n")
        self.save("server.lua", "print(1)\n")
        for args in (("init", "-q"), ("config", "user.email", "t@example.invalid"), ("config", "user.name", "Test"), ("config", "core.autocrlf", "false"),
                     ("add", "-A"), ("commit", "-q", "-m", "first"), ("tag", "live")):
            self.git(*args)
        shutil.copytree(self.repo / "resources", self.far / "resources")
        (self.far / "resources/forge-mailbox").mkdir()
        self.bridge = Bridge(self.far)
        self.bridge.start()
        self.addCleanup(self.bridge.ended.set)

    def git(self, *args) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True).stdout.decode().strip()

    def save(self, name: str, text: str) -> None:
        p = self.repo / SHOP / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def there(self, name: str = "server.lua") -> str | None:
        p = self.far / SHOP / name
        return p.read_text(encoding="utf-8") if p.is_file() else None

    def somebody_else(self) -> None:
        (self.far / SHOP / "server.lua").write_text("print('theirs')\n", encoding="utf-8", newline="\n")

    def watch(self) -> watcher.Watcher:
        door = Host(hosted.place(self.repo, "", base="resources", test_dir=str(self.far)))
        self.addCleanup(door.session.close)
        return watcher.Watcher(self.repo, door=door)

    def round(self, w: watcher.Watcher) -> dict:
        n, end = w.number, time.time() + 20
        while w.number == n and time.time() < end:
            w.step()
            time.sleep(0.05)
        self.assertGreater(w.number, n, "no event")
        return json.loads(w.events.read_text(encoding="utf-8").splitlines()[-1])

    def test_saved_sent_restarted_and_taken_back(self):
        w = self.watch()
        self.save("server.lua", "print(2)\n")
        self.save("extra.lua", "print('x')\n")
        event = self.round(w)
        self.assertTrue(event["ok"], event)
        self.assertEqual(("restarted", "print(2)\n", "print('x')\n"), (event["action"], self.there(), self.there("extra.lua")))
        self.assertTrue(self.bridge.reloads[-1]["refresh"])
        self.save("server.lua", "boom()\n")
        event = self.round(w)
        self.assertEqual((False, "shop/server.lua:1"), (event["ok"], event["errors"][0]["at"]), event)
        live = self.git("rev-parse", "live")
        out = w.door.close()
        self.assertEqual(2, out["taken_back"], out)
        self.assertEqual(("print(1)\n", None), (self.there(), self.there("extra.lua")))
        self.assertEqual(("boom()\n", live, {}), ((self.repo / SHOP / "server.lua").read_text(), self.git("rev-parse", "live"), trial.read(self.repo)))
        self.assertTrue("host push" in out["then"] and "--live" in out["then"], out)

    def test_a_file_that_is_locked_for_a_moment(self):
        """An editor or a virus scanner holds it: the round comes a look later, and nothing of the save is lost."""
        w = self.watch()
        self.save("server.lua", "print(2)\n")
        real, tries = w.round, []

        def locked():
            tries.append(1)
            if len(tries) < 3:
                w.pending = {}      # as the real one does before it opens a file
                raise PermissionError(13, "in use")
            real()
        with mock.patch.object(w, "round", locked):
            event = self.round(w)
        self.assertEqual((3, True, "restarted", "print(2)\n"), (len(tries), event["ok"], event["action"], self.there()))
        with mock.patch.object(w, "listen", side_effect=PermissionError(13, "in use")), self.assertRaises(PermissionError):
            for _ in range(watcher.TRIES + 2):      # one that stays locked is told, not looked at for ever
                w.listened = 0
                w.step()

    def test_a_script_that_does_not_compile_never_leaves_this_pc(self):
        w = self.watch()
        self.save("server.lua", "print(\n")
        self.assertFalse(self.round(w)["ok"])
        self.assertEqual(("print(1)\n", {}), (self.there(), trial.read(self.repo)))

    def test_a_change_of_somebody_else_is_not_overwritten(self):
        w = self.watch()
        self.somebody_else()
        self.save("server.lua", "print(2)\n")
        event = self.round(w)
        self.assertIn("NOTHING SENT", event["errors"][0]["text"])
        self.assertEqual("print('theirs')\n", self.there())
        self.assertIn("host sync", event["next"], "nothing is open, so there is nothing to end first")

    def test_what_somebody_changed_during_the_try_stays(self):
        w = self.watch()
        self.save("server.lua", "print(2)\n")
        self.round(w)
        self.somebody_else()
        out = w.door.close()
        self.assertEqual([f"{SHOP}/server.lua"], out["changed_by_others"])
        self.assertEqual("print('theirs')\n", self.there())

    def test_the_watcher_dies_and_stop_still_gives_the_files_back(self):
        run("dev", self.repo, "--test", self.far, "--base", "resources", code=0)
        self.addCleanup(session.stop, self.repo)
        self.save("server.lua", "print(2)\n")
        self.assertTrue(run("dev", "wait", "--server", self.repo, code=0)["ok"])
        self.assertEqual("print(2)\n", self.there())
        s = session.running(self.repo)
        process.kill_tree(s["pid"], s["born"])
        for what in ("push", "sync"):
            refused = run("host", what, "--server", self.repo, "--test", self.far, "--base", "resources", code=2)
            self.assertIn("dev stop", refused["next"], refused)
        self.assertIn("dev stop", run("dev", "wait", "--server", self.repo, code=2)["next"])
        back = run("dev", "stop", "--server", self.repo, code=0)
        self.assertEqual((1, "print(1)\n", {}), (back["taken_back"], self.there(), trial.read(self.repo)), back)

    def test_without_the_mailbox_nothing_starts(self):
        with mock.patch.object(Host, "_ask", side_effect=ForgeError("no answer", "")), self.assertRaises(ForgeError) as e:
            self.watch()
        self.assertIn("mailbox init", e.exception.next)

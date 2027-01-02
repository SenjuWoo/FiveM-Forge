"""Closing the game: by its own quit, from outside when it hangs, and never one that somebody plays elsewhere."""
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from support import ROOT, Temp, run

from fivemforge.server import game, live, process
from fivemforge.util import ForgeError

GAME = [("explorer.exe", 5, 1), ("FiveM.exe", 10, 5), ("FiveM_b3889_GTAProcess.exe", 11, 10), ("FiveM_ChromeBrowser", 12, 11), ("FiveM_Mod_Manager.exe", 77, 5)]
SECOND = [("FiveM.exe", 20, 5), ("FiveM_b3889_GTAProcess.exe", 21, 20)]
HERE = {"players": [{"id": 3}]}


class Closing(Temp):
    def close(self, rows=GAME, there=HERE, quits=True, after=(), **more):
        """`there`: who is on the server, or why it does not say. `quits`: does the game react? `after`: what the quit starts besides."""
        alive, killed = {pid: pid for _, pid, _ in rows}, []

        def call(server, op, args=None, timeout=45):
            if op == "players":
                if isinstance(there, Exception):
                    raise there
                return there
            rows_now.extend(after)
            alive.update({pid: pid for _, pid, _ in after})
            if quits is None:
                raise ForgeError("the game of player 3 did not answer within 15 s")
            if quits:
                alive.pop(11)
            return {}

        def kill(pid, since):
            killed.append(pid)
            for p in (pid, *(c for _, c, parent in rows if parent == pid)):
                alive.pop(p, None)

        rows_now = list(rows)
        with mock.patch.object(process, "WINDOWS", True), mock.patch.object(game, "_everything", lambda: rows_now), mock.patch.object(live, "call", call), \
                mock.patch.object(process, "born", alive.get), mock.patch.object(process, "kill_tree", kill):
            return game.close(self.dir, wait=0, **more), killed

    def test_by_its_own_quit(self):
        self.assertEqual(({"ok": True, "closed": "by its own quit"}, []), self.close())

    def test_one_that_hangs_is_ended_from_outside_and_nothing_else(self):
        for quits in (None, False):
            self.assertEqual(({"ok": True, "closed": "from outside"}, [10, 11]), self.close(quits=quits), "the starter and the game, not a tool with a similar name")
        self.assertEqual([10, 11], self.close(quits=None, after=SECOND)[1], "a game that was started meanwhile goes on")

    def test_one_that_is_not_on_this_server_is_left_alone(self):
        for there, more in (({"players": []}, {}), (ForgeError("no server answers"), {}), (HERE, {"player": 4})):
            with self.assertRaises(ForgeError) as e:
                self.close(there=there, **more)
            self.assertIn("--force", e.exception.fix)
        self.assertEqual([10, 11], self.close(there=ForgeError("no server answers"), force=True)[1])

    def test_two_games_are_never_guessed(self):
        for more in ({"there": {"players": []}, "force": True}, {"quits": None}):
            with self.assertRaises(ForgeError) as e:
                self.close([*GAME, *SECOND], **more)
            self.assertIn("2 games", str(e.exception))
        self.assertEqual("by its own quit", self.close([*GAME, *SECOND], player=3)[0]["closed"])

    def test_a_starter_that_is_gone(self):
        """Its number may belong to another program by now."""
        self.assertEqual([11], self.close([("notepad.exe", 10, 5), *GAME[2:]], quits=None)[1])
        self.assertEqual([11], self.close([("FiveM.exe", 15, 5), ("FiveM_GTAProcess.exe", 11, 15)], quits=None)[1], "born after the game: not its starter")

    def test_without_a_game(self):
        self.assertIn("no game", self.close([("FXServer.exe", 4, 1), *GAME[4:]])[0]["note"])

    @unittest.skipUnless(process.WINDOWS, "a snapshot of Windows")
    def test_what_runs_is_seen(self):
        self.assertIn(os.getpid(), [pid for _, pid, _ in game._everything()])

    @unittest.skipUnless(process.WINDOWS, "a job object of Windows")
    def test_a_program_ends_with_its_starter(self):
        """The hidden browser of a stopped `ui` stayed for hours."""
        code = ("import subprocess, sys, time\nfrom fivemforge.server.ties import with_us\np = with_us(subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']))\n"
                "print(p.pid, flush=True)\ntime.sleep(60)\n")
        starter = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
        self.addCleanup(starter.stdout.close)
        child = int(starter.stdout.readline())
        self.assertIsNotNone(process.born(child))
        starter.kill()
        starter.wait()
        until = time.time() + 20
        while process.born(child) and time.time() < until:
            time.sleep(0.1)
        self.assertIsNone(process.born(child))

    def test_the_options(self):
        self.assertIn("quit", str(run("capabilities", "live", code=0)))
        self.assertIn("--game", str(run("capabilities", "preflight", code=0)))


if __name__ == "__main__":
    unittest.main()

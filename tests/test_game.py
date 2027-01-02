"""Closing the game: by its own quit, from outside when it hangs, and never one that somebody plays elsewhere."""
import unittest
from unittest import mock

from support import Temp, run

from fivemforge.server import game, live, process
from fivemforge.util import ForgeError

PROGRAMS = [("FiveM.exe", 10), ("FiveM_b3889_GTAProcess.exe", 11), ("FiveM_ChromeBrowser", 12)]


class Closing(Temp):
    def close(self, seen, answer=None, **more):
        """`seen`: what runs at each look; the last stays."""
        looks = iter(seen)
        last = [PROGRAMS]

        def programs():
            last[0] = next(looks, last[0])
            return last[0]

        killed = []
        with mock.patch.object(game, "_programs", programs), mock.patch.object(live, "call", side_effect=answer, return_value={}), \
                mock.patch.object(process, "born", return_value=1), mock.patch.object(process, "kill_tree", lambda pid, since: killed.append(pid)):
            return game.close(self.dir, wait=0, **more), killed

    def test_by_its_own_quit(self):
        self.assertEqual(({"ok": True, "closed": "by its own quit"}, []), self.close([PROGRAMS, []]))

    def test_one_that_hangs_is_ended_from_outside(self):
        self.assertEqual(({"ok": True, "closed": "from outside"}, [10, 11, 12]), self.close([PROGRAMS, PROGRAMS, PROGRAMS, []]))

    def test_one_that_is_not_on_this_server_is_left_alone(self):
        for answer in (ForgeError("nobody is on the server"), ForgeError("no server answers")):
            with self.assertRaises(ForgeError) as e:
                self.close([PROGRAMS], answer)
            self.assertIn("--force", e.exception.fix)
        self.assertEqual([10, 11, 12], self.close([PROGRAMS, PROGRAMS, []], ForgeError("no server answers"), force=True)[1])

    def test_two_games_are_never_guessed(self):
        with self.assertRaises(ForgeError):
            self.close([[*PROGRAMS, ("FiveM_b3889_GTAProcess.exe", 21)]], ForgeError("no server answers"), force=True)

    def test_without_a_game(self):
        self.assertIn("no game", self.close([[]])[0]["note"])

    def test_the_server_is_no_game(self):
        for name, mine, is_game in (("FXServer.exe", False, False), ("FiveM.exe", True, False), ("FiveMSomething.exe", False, False), ("FiveM_b3889_GTAProcess.exe", True, True)):
            self.assertEqual((mine, is_game), (bool(game.ITS_OWN.match(name)), bool(game.GAME.match(name))), name)

    def test_the_options(self):
        self.assertIn("quit", str(run("capabilities", "live", code=0)))
        self.assertIn("--game", str(run("capabilities", "preflight", code=0)))


if __name__ == "__main__":
    unittest.main()

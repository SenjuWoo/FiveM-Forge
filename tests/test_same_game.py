"""A test server runs the same game as the live one, or FiveM restarts each time somebody goes from one to the other."""
import os
import unittest
from pathlib import Path

from support import Temp, run

from fivemforge.server import devcopy, samegame, settings

LIVE = ('endpoint_add_tcp "0.0.0.0:30120"\nendpoint_add_udp "0.0.0.0:30120"\nsv_pureLevel 1\nsv_enforceGameBuild 3717\n'
        'increase_pool_size "MapDataLoadedNode" 1000\nsv_maxClients 64\nsv_licenseKey "abc123private"\n')
SAME = ["set sv_pureLevel 1", "set sv_enforceGameBuild 3717", 'increase_pool_size "MapDataLoadedNode" 1000']


class SameGame(Temp):
    def setUp(self):
        super().setUp()
        self.live = self.dir / "city"
        self.live.mkdir()
        (self.live / "server.cfg").write_text(LIVE)

    def create(self, folder: Path, *more):
        return run("server", "create", folder, *more, code=0)

    def rows(self, folder: Path) -> list[str]:
        return (folder / "server.cfg").read_text("utf-8").split("\n")

    def test_a_server_in_the_project_of_a_live_one(self):
        own = self.live / "private/test"
        d = self.create(own)
        self.assertEqual(SAME, d["same_game"]["set"], d)
        rows = self.rows(own)
        self.assertLess(rows.index(SAME[1]), min(i for i, x in enumerate(rows) if x.startswith("ensure")), "before anything starts")
        self.assertNotIn("abc123private", "".join(rows))
        self.assertIn("same_game", samegame.match(own))
        self.assertEqual(rows, self.rows(own), "a second time changes nothing")

    def test_the_live_one_changes_later(self):
        own = self.live / "private/test"
        self.create(own)
        (self.live / "server.cfg").write_text(LIVE.replace("3717", "3889").replace("sv_pureLevel 1\n", ""))
        samegame.match(own)
        self.assertEqual(1, self.rows(own).count("set sv_enforceGameBuild 3889"))
        self.assertNotIn("3717", "\n".join(self.rows(own)))
        self.assertNotIn(SAME[0], self.rows(own))

    def test_what_somebody_set_here_stays_and_is_named(self):
        own = self.live / "private/test"
        self.create(own)
        file = own / "server.cfg"
        file.write_text(file.read_text("utf-8") + "\nsv_enforceGameBuild 3570\n", "utf-8")
        d = samegame.match(own)
        self.assertEqual(["sv_enforceGameBuild is 3570 here and 3717 on the live server"], d["restarts_the_game"])
        self.assertNotIn(SAME[1], self.rows(own))

    def test_named_and_by_the_folder_one_stands_in(self):
        self.create(self.dir / "a", "--live", self.live)
        self.assertEqual(str(self.live.resolve()), settings(self.dir / "a")["live"])
        self.assertIn(SAME[1], self.rows(self.dir / "a"))
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(self.live)
        self.create(self.dir / "b")
        os.chdir(before)
        self.assertIn("same_game", samegame.match(self.dir / "b"), "it is remembered for the next start")
        self.assertIn("server.cfg", run("server", "create", self.dir / "c", "--live", self.dir, code=2)["error"])

    def test_who_is_left_alone(self):
        alone = self.dir / "alone"
        self.assertNotIn("same_game", self.create(alone))
        before = (self.live / "server.cfg").read_bytes()
        outer = self.dir / "server.cfg"
        outer.write_text("sv_enforceGameBuild 3570\n")
        self.assertEqual({}, samegame.match(self.live), "a server that others reach is never written")
        self.assertEqual(before, (self.live / "server.cfg").read_bytes())
        self.assertNotIn("same_game", self.create(self.live / "new", "--edition", "enhanced"))

    def test_a_copy_has_them_from_its_original(self):
        (self.live / "core").mkdir()
        (self.live / "core/fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\n")
        devcopy.devcopy(self.live, self.dir / "copy")
        text = (self.dir / "copy/server.cfg").read_text("utf-8")
        for x in ("sv_enforceGameBuild 3717", "sv_pureLevel 1", "increase_pool_size"):
            self.assertIn(x, text)


if __name__ == "__main__":
    unittest.main()

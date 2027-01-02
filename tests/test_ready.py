"""`server create --ready` and `server admin`: from an empty folder to a server that waits for its licence key, and who is an admin of it."""
from __future__ import annotations

import subprocess
import unittest
from pathlib import Path
from unittest import mock

from support import Temp, needs, run

from fivemforge.server import cfg, create, database, live, process, ready


class Ready(Temp):
    def tearDown(self):
        for folder in self.dir.iterdir():
            if (folder / ".fivemforge/database.json").is_file():
                database.stop(folder)
        super().tearDown()

    def one(self, framework: str) -> None:
        folder = self.dir / f"my {framework}"
        d = run("server", "create", folder, "--framework", framework, "--ready", "--resource", "shop:myshop", "--admin", "fivem:1234567",
                *(["--edition", "enhanced"] if framework == "ox" else []), code=0)
        self.assertTrue(all(s["ok"] for s in d["steps"]), d["steps"])
        self.assertEqual(9, len(d["steps"]))
        self.assertGreater(len(database.query(folder, "SHOW TABLES", 1000)["rows"]), 1)
        tracked = subprocess.run(["git", "ls-files"], cwd=folder, capture_output=True, text=True).stdout.splitlines()
        self.assertIn("resources/[local]/myshop/fxmanifest.lua", tracked)
        self.assertFalse([f for f in tracked if f.endswith(("secrets.cfg", "token.txt"))])
        paper = (folder / "FORGE.md").read_text(encoding="utf-8")
        self.assertIn("How to upload", paper)
        self.assertNotIn("not under git", paper)
        self.assertEqual("empty", cfg.licence(cfg.parse(folder))["state"])
        self.assertIn("portal.cfx.re", d["a_person_must"])

    def begins(self, framework: str, *more) -> None:
        """Nobody names a resource: the server has a job, whose name the framework knows, and a map."""
        folder = self.dir / framework
        d = run("server", "create", folder, "--framework", framework, "--ready", *more, code=0)
        self.assertTrue(all(s["ok"] for s in d["steps"]), d["steps"])
        self.assertTrue((folder / "resources/[local]/my_map/stream/my_map.ymap").is_file())
        self.assertTrue((folder / "resources/[local]/my_job/config/shared.lua").is_file())
        if framework == "ox":
            self.assertEqual(3, len(database.query(folder, "SELECT * FROM ox_group_grades WHERE `group` = 'mechanic'")["rows"]))
        if framework == "esx":
            self.assertIn("boss", str(database.query(folder, "SELECT name FROM job_grades WHERE job_name = 'mechanic'")["rows"]))

    @needs("fxserver", "sim", "libs", "mariadb", "qbox")
    def test_qbox(self):
        self.one("qbox")

    @needs("fxserver", "sim", "libs", "mariadb", "esx")
    def test_esx(self):
        self.one("esx")

    @needs("fxserver", "sim", "libs", "mariadb", "qbcore")
    def test_qbcore(self):
        self.one("qbcore")

    @needs("fxserver-enhanced", "sim", "libs", "mariadb", "ox")
    def test_ox(self):
        self.one("ox")

    @needs("fxserver", "sim", "libs", "mariadb", "esx")
    def test_begins_with_a_job_and_a_map_on_esx(self):
        self.begins("esx")

    @needs("fxserver", "sim", "libs", "mariadb", "qbox")
    def test_begins_with_a_job_and_a_map_on_qbox(self):
        self.begins("qbox")

    @needs("fxserver", "sim", "libs", "mariadb", "qbcore")
    def test_begins_with_a_job_and_a_map_on_qbcore(self):
        self.begins("qbcore")

    @needs("fxserver", "sim", "libs", "mariadb", "ox")
    def test_begins_with_a_job_and_a_map_on_ox(self):
        self.begins("ox")

    @needs("fxserver", "sim", "libs", "mariadb")
    def test_begins_with_a_job_and_a_map_on_a_core_of_its_own(self):
        live = self.dir / "live"
        live.mkdir()
        (live / "server.cfg").write_text("sv_enforceGameBuild 3717\n")
        self.begins("own", "--live", live)
        self.assertIn("set sv_enforceGameBuild 3717", (self.dir / "own/server.cfg").read_text("utf-8"))

    def test_asks_for_every_download_at_once_and_writes_nothing(self):
        with mock.patch.object(ready, "missing", return_value=["libs", "qbox", "mariadb"]):
            d = run("server", "create", self.dir / "a", "--framework", "qbox", "--ready", code=2)
        self.assertEqual("fivemforge setup libs qbox mariadb", d["next"])
        self.assertFalse((self.dir / "a").exists())

    def test_wrong_words_before_anything_is_written(self):
        for bad in ("nosuch:x", "shop:My Shop", "shop:../x"):
            run("server", "create", self.dir / "a", "--ready", "--resource", bad, code=2)
        self.assertIn("--ready", run("server", "create", self.dir / "a", "--resource", "shop:x", code=2)["error"])
        run("server", "create", self.dir / "a", "--ready", "--admin", "bob", code=2)
        self.assertFalse((self.dir / "a").exists())

    @needs("libs")
    def test_a_creation_that_breaks_off_leaves_nothing(self):
        with mock.patch.object(create, "_permissions", side_effect=OSError("disk full")):
            run("server", "create", self.dir / "a", code=2)
        self.assertEqual([], list(self.dir.iterdir()))

    @needs("libs", "rage", "texconv")
    def test_a_step_that_fails_names_itself_and_keeps_the_server(self):
        with mock.patch.object(ready, "missing", return_value=[]), mock.patch.object(ready, "_check", side_effect=ready.ForgeError("2 errors", "read them")):
            d = run("server", "create", self.dir / "a", "--ready", code=1)
        self.assertEqual("stopped at: reading every file", d["error"])
        self.assertTrue((self.dir / "a/server.cfg").is_file())


class Admin(Temp):
    def server(self, framework: str = "") -> Path:
        self.write("s/server.cfg", 'exec permissions.cfg\nendpoint_add_tcp "127.0.0.1:30120"\n')
        self.write("s/permissions.cfg", "# rights\n# add_principal identifier.fivem:1234567 group.admin\n\nadd_ace group.admin command allow\n")
        self.write("s/resources/.keep", "")
        self.write("s/.fivemforge.json", '{"server": {"framework": "%s"}}' % framework if framework else "{}")
        return self.dir / "s"

    def test_there_and_back_leaves_the_file_as_it_was(self):
        s = self.server()
        before = (s / "permissions.cfg").read_bytes()
        d = run("server", "admin", "add", "fivem:42", "--server", s, "--name", 'Sam; quit "x"', code=0)
        self.assertEqual("group.admin", d["group"])
        self.assertIn("next start", d["counts"])
        self.assertIn(b"# admin: Sam quit x", (s / "permissions.cfg").read_bytes())
        self.assertEqual("was there already", run("server", "admin", "add", "FIVEM:42", "--server", s, code=0)["note"].split(";")[0])
        self.assertEqual(["fivem:42"], [x["id"] for x in run("server", "admin", "list", s, code=0)["admins"]])
        run("server", "admin", "remove", "fivem:42", "--server", s, code=0)
        self.assertEqual(before, (s / "permissions.cfg").read_bytes())
        self.assertIn("no group", run("server", "admin", "remove", "fivem:42", "--server", s, code=2)["error"])

    def test_the_group_the_framework_asks_for(self):
        for framework, group in (("qbcore", "qbcore.god"), ("qbox", "group.admin"), ("esx", "group.admin"), ("ox", "group.admin")):
            with self.subTest(framework):
                self.assertEqual(group, run("server", "admin", "add", "fivem:42", "--server", self.server(framework), code=0)["group"])

    def test_a_group_nobody_gave_a_right(self):
        d = run("server", "admin", "add", "fivem:42", "--group", "helper", "--server", self.server(), code=0)
        self.assertIn("add_ace group.helper", d["still_missing"])

    def test_one_file_with_windows_line_ends(self):
        s = self.server()
        (s / "server.cfg").write_bytes(b'endpoint_add_tcp "127.0.0.1:30120"\r\nset x 1\r\n')
        run("server", "admin", "add", "fivem:42", "--server", s, code=0)
        self.assertEqual(b'endpoint_add_tcp "127.0.0.1:30120"\r\nset x 1\r\nadd_principal identifier.fivem:42 group.admin\r\n', (s / "server.cfg").read_bytes())

    def test_a_line_with_more_than_one_command_is_left_to_the_person(self):
        s = self.server()
        self.write("s/permissions.cfg", "add_principal identifier.fivem:42 group.admin; set x 1\n")
        self.assertIn("more than this one command", run("server", "admin", "remove", "fivem:42", "--server", s, code=2)["error"])
        self.assertIn("set x 1", (s / "permissions.cfg").read_text())

    def test_wrong_words(self):
        s = self.server()
        for bad in ("bob", "ip:127.0.0.1", "fivem:", "fivem:1 group.admin", "license:abc", "7"):
            with self.subTest(bad):
                run("server", "admin", "add", bad, "--server", s, code=2)
        run("server", "admin", "add", "--server", s, code=2)
        run("server", "admin", "make", "fivem:42", "--server", s, code=2)
        run("server", "admin", "add", "fivem:42", "--group", "a b", "--server", s, code=2)
        self.assertNotIn("fivem:42", (s / "permissions.cfg").read_text())

    def test_a_player_by_number_and_the_running_server(self):
        s, said = self.server(), []
        players = {"players": [{"id": 3, "name": "Sam", "fivem": "fivem:42"}, {"id": 4, "name": "Ann"}]}
        with mock.patch.object(live, "call", return_value=players), mock.patch.object(process, "state", return_value={"phase": "ready"}), \
                mock.patch.object(process, "run", side_effect=lambda server, line, wait: said.append(line)):
            self.assertIn("at once", run("server", "admin", "add", "3", "--server", s, code=0)["counts"])
            self.assertIn("Ann", run("server", "admin", "add", "4", "--server", s, code=2)["error"])
            self.assertIn("3 Sam", run("server", "admin", "add", "9", "--server", s, code=2)["fix"])
        self.assertEqual(["add_principal identifier.fivem:42 group.admin"], said)


if __name__ == "__main__":
    unittest.main()

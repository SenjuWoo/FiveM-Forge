"""Running a server for real: a new build and the way back, backup and restore, files for Linux, migrations. Recipes: test_operations_recipe."""

import configparser
import contextlib
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from support import ROOT, Temp, needs, run

from fivemforge.server import artifacts, backup, database, host, migrate, process, scan, update
from fivemforge.util import ForgeError

TEMPLATES = ROOT / "src/fivemforge/templates"


def tree(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---- server update --------------------------------------------------------------------------------------------------------------------


class Lists(Temp):
    def test_build_lists_without_a_connection(self):
        """`server artifacts` offline: what the official list said when it was last read, with that day."""
        rows = {"recommended": {"build": 39001, "txadmin": "9", "url": "u"}, "latest": {"build": 39100, "txadmin": "9", "url": "u"}, "support": {39001: "2027-03-01"}}
        gone = mock.patch.object(artifacts, "legacy_builds", side_effect=ForgeError("offline mode, not fetched"))
        with mock.patch.object(artifacts, "home", return_value=self.dir / "home"):
            with gone:
                never = artifacts.overview("legacy")
            self.assertEqual((artifacts.PINS["legacy"]["build"], artifacts.SEEN["on"]), (never["legacy"]["recommended"]["build"], never["as_of"]))
            with mock.patch.object(artifacts, "legacy_builds", return_value=rows):
                self.assertNotIn("as_of", artifacts.overview("legacy"))
            with gone:
                again = artifacts.overview("legacy")
                self.assertEqual(39100, artifacts.resolve("legacy", "latest"))
            self.assertEqual("supported until 2027-03-01", again["legacy"]["support"]["39001"])
            self.assertIn("could not be read", again["note"])


class Update(Temp):
    """Builds that are only a few files; a real one is started in the last test."""

    def setUp(self):
        super().setUp()
        self.live = self.build("my server/build", 11111)
        self.write("my server/build/start.cmd", "rem mine\n")
        self.builds = {n: self.build(f"forge/{n}", n, mark=True) for n in (11111, 22222)}
        self.found: dict[int, list] = {}
        self.patches = [
            mock.patch.object(artifacts, "installed", lambda edition: sorted(self.builds)),
            mock.patch.object(artifacts, "folder", lambda edition, build=None: self.builds[build]),
            mock.patch.object(artifacts, "resolve", lambda edition, wanted: int(wanted)),
            mock.patch.object(update, "_tried", lambda edition, build, exe, server: {"findings": self.found.get(build, [])}),
        ]
        for p in self.patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self.patches])

    def build(self, rel: str, number: int, mark: bool = False) -> Path:
        for exe in ("FXServer.exe", "alpine/opt/cfx-server/FXServer", "run.sh"):
            self.write(f"{rel}/{exe}", f"program v1.0.0.{number} \n")
        self.write(f"{rel}/citizen/{number}.txt", "x")
        if mark:
            self.write(f"{rel}/.artifact.json", json.dumps({"edition": "legacy", "build": number, "checked": "pinned SHA-256"}))
        return self.dir / rel

    def test_there_and_back(self):
        before = tree(self.live.parent)
        dry = run("server", "update", self.live, "--to", "22222", "--dry-run", code=0)
        self.assertEqual((11111, 22222, True), (dry["from"], dry["to"], dry["dry_run"]))
        self.assertEqual(before, tree(self.live.parent), "a dry run writes nothing")

        d = run("server", "update", self.live, "--to", "22222", code=0)
        self.assertEqual((True, ["start.cmd"]), (d["changed"], d["left_in_old_build"]))
        self.assertTrue((self.live / "citizen/22222.txt").is_file())
        self.assertFalse((self.live / "citizen/11111.txt").exists(), "nothing of the old build stays in the new one")
        self.assertTrue((self.live.parent / "build.old/start.cmd").is_file())
        self.assertFalse(run("server", "update", self.live, "--to", "22222", code=0)["changed"])

        self.assertTrue(run("server", "update", self.live, "--undo", "--dry-run", code=0)["dry_run"])
        self.assertTrue((self.live / "citizen/22222.txt").is_file())
        d = run("server", "update", self.live, "--undo", code=0)
        self.assertEqual((22222, 11111), (d["from"], d["to"]))
        self.assertTrue((self.live / "start.cmd").is_file())
        self.assertEqual(22222, run("server", "update", self.live, "--undo", code=0)["to"], "a second undo goes forward again")
        self.assertEqual(["build", "build.old"], sorted(p.name for p in self.live.parent.iterdir()), "nothing else is left behind")

    def test_a_build_that_refuses_the_server_changes_nothing(self):
        self.found[22222] = [{"rule": "SCAN", "level": "error", "message": "no"}]
        before = tree(self.live.parent)
        d = run("server", "update", self.live, "--to", "22222", code=1)
        self.assertEqual((False, 1), (d["changed"], len(d["errors"])))
        self.assertEqual(before, tree(self.live.parent))

    def test_an_error_the_server_had_before_does_not_stop_it(self):
        self.write("srv/server.cfg", "ensure broken\n")
        self.found = {n: [{"rule": "MANIFEST", "level": "error", "message": "broken"}] for n in (11111, 22222)}
        d = run("server", "update", self.live, "--to", "22222", "--server", self.dir / "srv", code=0)
        self.assertIn("errors the old one has too (1)", d["started"])

    def test_a_failure_in_the_middle_goes_back(self):
        before, real, calls = tree(self.live.parent), update.replace_retry, []

        def second_fails(a, b):
            calls.append(a)
            if len(calls) == 2:
                raise PermissionError(13, "in use")
            real(a, b)

        with mock.patch.object(update, "replace_retry", second_fails):
            self.assertIn("nothing was changed", run("server", "update", self.live, "--to", "22222", code=2)["error"])
        self.assertEqual(before, tree(self.live.parent))

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root may write to everything")
    def test_a_program_that_runs_is_refused(self):
        exe = self.live / ("FXServer.exe" if os.name == "nt" else "alpine/opt/cfx-server/ld-musl-x86_64.so.1")
        exe.write_bytes(b"v1.0.0.11111 ")
        exe.chmod(0o444)  # answers like the file of a running program: it cannot be opened for writing
        self.addCleanup(exe.chmod, 0o666)
        self.assertIn("running", run("server", "update", self.live, "--to", "22222", code=2)["error"])
        self.assertFalse((self.live.parent / "build.old").exists())

    def test_data_in_the_build_folder_is_refused(self):
        self.write("my server/build/txData/admins.json", "[]")
        d = run("server", "update", self.live, "--to", "22222", code=2)
        self.assertIn("txData", d["error"])
        self.assertIn("text", run("guide", d["next"].split()[-1], code=0), "the section it names is there")

    def test_a_server_the_forge_starts_changes_its_number(self):
        self.write("srv/server.cfg", "ensure shop\n")
        self.write("srv/.fivemforge.json", '{"server": {"edition": "legacy", "build": 11111}}')
        with mock.patch.object(artifacts, "require", lambda edition, build=None: (build or 11111, Path("x"))):
            known = {"rule": "SCAN", "level": "error", "message": "always there"}
            self.found = {11111: [known], 22222: [known, {"rule": "SCAN", "level": "error", "message": "new"}]}
            d = run("server", "update", self.dir / "srv", "--to", "22222", code=1)
            self.assertEqual(["new"], [e["message"] for e in d["errors"]], "only what the new build adds counts")
            self.found[22222].pop()
            self.assertTrue(run("server", "update", self.dir / "srv", "--to", "22222", code=0)["changed"])
            own = json.loads((self.dir / "srv/.fivemforge.json").read_text())["server"]
            self.assertEqual((22222, 11111), (own["build"], own["previous_build"]))
            self.assertEqual(11111, run("server", "update", self.dir / "srv", "--undo", code=0)["to"])
            archive = self.write("build.zip" if artifacts.WINDOWS else "build.tar.xz", "")
            self.assertIn("server folder", run("server", "update", self.dir / "srv", "--to", archive, code=2)["error"])

    def test_wrong_input(self):
        (self.dir / "empty").mkdir()
        for args, word in (
            ((self.dir / "nowhere",), "no such folder"),
            ((self.dir / "empty",), "neither a server program"),
            ((self.live, "--to", "gone.zip"), "no such file"),
            ((self.live, "--to", self.write("build.7z", "")), "not the build for this system"),
        ):
            with self.subTest(word):
                d = run("server", "update", *args, code=2)
                self.assertIn(word, d["error"])
                self.assertTrue(d["fix"])
        self.assertIn("my server/build", run("server", "update", self.live.parent, code=2)["next"], "the folder inside is named")
        with mock.patch.object(update, "offline", return_value=True):
            self.assertIn("11111", run("server", "update", self.live, "--to", "33333", code=2)["fix"], "without the network: what is there")

    def test_an_archive_is_looked_at_before_it_counts(self):
        with zipfile.ZipFile(self.dir / "a.zip", "w") as z:
            z.writestr("readme.txt", "x")
        with self.assertRaisesRegex(ForgeError, "holds none of"):
            artifacts.unpack(self.dir / "a.zip", self.dir / "one", "legacy")
        with zipfile.ZipFile(self.dir / "b.zip", "w") as z:
            z.writestr("FXServer.exe", "x")
        self.assertEqual("pinned SHA-256", artifacts.unpack(self.dir / "b.zip", self.dir / "two", "legacy", pinned=True))
        unsigned = mock.patch.object(artifacts, "_signature", return_value="NotSigned, signer unknown")
        with mock.patch.object(artifacts, "WINDOWS", True), unsigned, self.assertRaisesRegex(ForgeError, "not signed by Rockstar Games"):
            artifacts.unpack(self.dir / "b.zip", self.dir / "three", "legacy")

    @needs("fxserver")
    def test_a_program_the_forge_did_not_install_is_really_started(self):
        for p in self.patches[:2]:
            p.stop()
        self.patches = self.patches[2:]
        self.write("srv/resources/shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        number, exe = artifacts.require("legacy")
        with mock.patch.object(artifacts, "require", side_effect=AssertionError("it was given the program")):
            got = scan.scan(self.dir / "srv", "legacy", number, exe=exe)
        self.assertEqual([], [f for f in got["findings"] if f["level"] == "error"], got)

    def test_a_start_that_loses_its_output_is_repeated(self):
        self.write("srv/resources/shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        lost = {"lines": ["Fatal Error: no key"], "ended": "match", "code": 0, "seconds": 1.0}
        whole = {**lost, "lines": ["[           resources] Scanning resources.", *lost["lines"]]}
        for answers, starts in (([lost, lost, whole], 3), ([lost] * 8, 8), ([{**lost, "ended": "timeout"}], 1)):
            with mock.patch.object(scan, "run_until", side_effect=answers) as started, mock.patch.object(scan.time, "sleep"):
                if answers[-1] is whole:
                    scan.scan(self.dir / "srv", "legacy", 1, exe=Path("FXServer.exe"))
                else:
                    with self.assertRaisesRegex(ForgeError, "before it read the resources|gave no result"):
                        scan.scan(self.dir / "srv", "legacy", 1, exe=Path("FXServer.exe"))
            self.assertEqual(starts, started.call_count)


# ---- backup and restore ------------------------------------------------------------------------------------------------------------------


class Files(Temp):
    """Everything about a backup that needs no database."""

    def setUp(self):
        super().setUp()
        self.s = self.dir / "txData/city.base"
        for rel, text in {
            "server.cfg": "exec secrets.cfg\nensure shop\n",
            "secrets.cfg": 'sv_licenseKey ""\n',
            "resources/[local]/shop/fxmanifest.lua": "fx_version 'cerulean'\ngame 'gta5'\n",
            "resources/[local]/shop/.git/HEAD": "x",
            "cache/files/a": "x",
            "logs/a.log": "x",
            "db/default/CURRENT": "x",
            "db/default/LOCK": "",
            "db/default/1.sst": "keys",
        }.items():
            self.write(f"txData/city.base/{rel}", text)
        (self.s / "resources/[empty]").mkdir()
        self.write("txData/admins.json", '[{"name": "someone"}]')
        self.write("txData/default/config.json", "{}")
        self.write("txData/default/data/playersDB.json", '{"players": [')
        self.write("txData/default/data/playersDB.backup.json", '{"players": [1]}')

    def zip(self, *args, code=0) -> dict:
        return run("server", "backup", self.s, "--out", self.dir / "out", *args, code=code)

    def test_what_goes_in(self):
        live = sqlite3.connect(self.s / "notes.db")
        self.addCleanup(live.close)
        live.executescript("PRAGMA journal_mode = WAL; CREATE TABLE t (n); INSERT INTO t VALUES (1);")
        before = sorted(tree(self.dir))
        self.assertTrue(self.zip("--dry-run")["dry_run"])
        self.assertEqual(before, sorted(tree(self.dir)), "a dry run writes nothing")

        d = self.zip()
        self.assertEqual((None, ["notes.db"]), (d["database"], d["sqlite"]))
        self.assertLessEqual({"cache", "logs", "resources/[local]/shop/.git"}, set(d["left_out"]))
        with zipfile.ZipFile(d["zip"]) as z:
            names = set(z.namelist())
            z.extract("server/notes.db", self.dir / "x")
            players = json.loads(z.read("txdata/default/data/playersDB.json"))
        self.assertLessEqual(
            {"server/secrets.cfg", "server/resources/[empty]/", "server/db/default/1.sst", "txdata/admins.json", "txdata/default/config.json"}, names
        )
        self.assertFalse([n for n in names if ".git" in n or "cache/" in n or n.endswith(("-wal", "-shm"))])
        self.assertEqual([1], players["players"], "a half written player list is replaced by txAdmin's own copy")
        self.assertIn("playersDB.backup.json", d["damaged"][0])
        with contextlib.closing(sqlite3.connect(self.dir / "x/server/notes.db")) as copy:
            self.assertEqual([(1,)], copy.execute("SELECT n FROM t").fetchall(), "with what stood in the -wal file only")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root may write to everything")
    def test_a_store_that_is_in_use_is_named_and_left(self):
        lock = self.s / "db/default/LOCK"
        lock.chmod(0o444)  # answers like the lock of a running server: it cannot be opened for writing
        self.addCleanup(lock.chmod, 0o666)
        d = self.zip()
        self.assertEqual(["db/default"], list(d["not_saved"]))
        with zipfile.ZipFile(d["zip"]) as z:
            self.assertFalse([n for n in z.namelist() if "/db/" in n])
        self.assertIn("running", run("server", "restore", self.s, "--from", d["zip"], code=2)["error"])

    def test_restore_and_undo(self):
        d = self.zip()
        saved = {k: v for k, v in tree(self.s).items() if not k.startswith(("cache/", "logs/")) and "/.git/" not in k}
        self.write("txData/city.base/server.cfg", "ensure nothing\n")
        self.write("txData/city.base/resources/new/fxmanifest.lua", "game 'gta5'\n")
        shutil.rmtree(self.s / "resources/[local]")
        broken = tree(self.s)

        plan = run("server", "restore", self.s, "--from", d["zip"], "--dry-run", code=0)
        self.assertEqual(["server.cfg"], plan["files"]["changed"]["items"])
        self.assertEqual(["resources/new/fxmanifest.lua"], plan["files"]["goes_away"]["items"])
        self.assertIn("copy back", plan["newer"])
        self.assertEqual(["resources/[local]/shop/fxmanifest.lua"], plan["files"]["comes_back"]["items"])
        self.assertEqual(broken, tree(self.s))
        self.assertIn("txdata/admins.json", plan["txadmin"]["files"])

        run("server", "restore", self.s, "--from", d["zip"], code=0)
        now = {k: v for k, v in tree(self.s).items() if not k.startswith((".fivemforge/", "cache/", "logs/"))}
        self.assertEqual(saved, now)
        self.assertTrue((self.s / "cache/files/a").is_file(), "what a backup leaves out is not touched")
        run("server", "restore", self.s, "--undo", code=0)
        self.assertEqual(broken, {k: v for k, v in tree(self.s).items() if not k.startswith(".fivemforge/")})

    def test_only_a_part(self):
        d = self.zip("--without", "resources")
        self.assertIn("resources", d["left_out"])
        self.write("txData/city.base/server.cfg", "ensure nothing\n")
        self.write("txData/city.base/resources/new/fxmanifest.lua", "game 'gta5'\n")
        run("server", "restore", self.s, "--from", d["zip"], code=0)
        self.assertIn("ensure shop", (self.s / "server.cfg").read_text())
        self.assertTrue((self.s / "resources/new/fxmanifest.lua").is_file(), "today's resources stay")

    def test_a_restore_that_fails_changes_nothing(self):
        d = self.zip()
        self.write("txData/city.base/server.cfg", "ensure nothing\n")
        before, real, calls = tree(self.s), backup.replace_retry, []

        def fifth_fails(a, b):
            calls.append(a)
            if len(calls) == 5:
                raise PermissionError(13, "in use")
            real(a, b)

        with mock.patch.object(backup, "replace_retry", fifth_fails):
            self.assertIn("nothing was changed", run("server", "restore", self.s, "--from", d["zip"], code=2)["error"])
        self.assertEqual(before, {k: v for k, v in tree(self.s).items() if not k.startswith(".fivemforge/")})

    def test_keep(self):
        first = self.dir / "out/city_base-20200101-000000.zip"
        run("server", "backup", self.s, "--out", first, code=0)
        shutil.copy(first, self.dir / "out/city_base-20200102-000000.zip")
        self.write("other/city.base/server.cfg", "")
        run("server", "backup", self.dir / "other/city.base", "--out", self.dir / "out/city_base-20200103-000000.zip", code=0)
        self.write("out/city_base-20200104-000000.zip", "no backup")
        self.assertEqual([first.name], self.zip("--keep", 2)["deleted_old"], "only its own, though another server has the same name")
        self.assertEqual(4, len(list((self.dir / "out").iterdir())))
        self.zip("--keep", 0, code=2)

    def test_wrong_input(self):
        good = self.zip()["zip"]
        broken = self.dir / "broken.zip"
        broken.write_bytes(Path(good).read_bytes()[:-200])
        with zipfile.ZipFile(self.dir / "newer.zip", "w") as z:
            z.writestr("backup.json", '{"format": 9}')
        self.write("photos/one.txt", "x")
        for args, word in (
            (("backup", self.dir / "photos"), "server.cfg"),
            (("backup", self.s, "--out", self.s / "backups"), "inside the server folder"),
            (("backup", self.s, "--out", good), "exists"),
            (("backup", self.s, "--txdata", self.dir / "photos"), "admins.json"),
            (("restore", self.s), "which backup"),
            (("restore", self.s, "--from", "gone.zip"), "no such file"),
            (("restore", self.s, "--from", self.s / "server.cfg"), "not a whole backup"),
            (("restore", self.s, "--from", broken), "not a whole backup"),
            (("restore", self.s, "--from", self.dir / "newer.zip"), "format 9"),
            (("restore", self.dir / "photos", "--from", good), "something else"),
            (("restore", self.s, "--undo"), "no restore to undo"),
        ):
            with self.subTest(args[-1]):
                d = run("server", *args, code=2)
                self.assertIn(word, d["error"] + d["fix"])
        with mock.patch.object(process, "state", return_value={"running": True}):
            self.assertIn("running", run("server", "restore", self.s, "--from", good, code=2)["error"])

    def test_a_database_elsewhere_is_not_contacted(self):
        scheme, word = "mysql", os.urandom(8).hex()
        self.write("txData/city.base/secrets.cfg", f'set mysql_connection_string "{scheme}://game:{word}@db.example.com/live"\n')
        with mock.patch.object(database, "_rows", side_effect=AssertionError):
            d = self.zip(code=2)
        self.assertIn("db.example.com", d["error"])
        self.assertNotIn(word, json.dumps(d))
        self.assertIsNone(self.zip("--without", "database")["database"])

    def test_accounts_leave_a_dump_and_data_does_not_change(self):
        text = (
            b"/*!50003 CREATE*/ /*!50017 DEFINER=`root`@`old`*/ /*!50003 TRIGGER t BEFORE INSERT ON a FOR EACH ROW SET NEW.b = 1 */;;\n"
            b"CREATE DEFINER=`root`@`%` PROCEDURE p() SELECT 1;\nINSERT INTO `a` VALUES ('CREATE DEFINER=`x`@`y` stays');\n"
        )
        p = self.dir / "dump.sql"
        p.write_bytes(text)
        database._drop_definers(p)
        got = p.read_bytes()
        self.assertEqual(1, got.count(b"DEFINER"))
        self.assertIn(b"'CREATE DEFINER=`x`@`y` stays'", got)
        self.assertIn(b"CREATE PROCEDURE p()", got)


@needs("mariadb")
class WithDatabase(unittest.TestCase):
    """One server with a real MariaDB, saved, damaged and brought back."""

    SQL = """
CREATE TABLE players (id INT NOT NULL AUTO_INCREMENT PRIMARY KEY, name VARCHAR(60) NOT NULL, face BLOB NULL, cash INT NOT NULL)
  ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
CREATE TABLE cars (plate VARCHAR(8) NOT NULL PRIMARY KEY, owner INT NOT NULL, CONSTRAINT fk_owner FOREIGN KEY (owner) REFERENCES players (id))
  ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;
CREATE TABLE old_log (line VARCHAR(20)) ENGINE = MyISAM;
INSERT INTO players (name, face, cash) VALUES ('Jörg \U0001f600 O''Neil', x'00FF27', 5), ('one\\\\two; -- c', NULL, 7);
INSERT INTO cars VALUES ('ABC 123', 1);
INSERT INTO old_log VALUES ('x');
CREATE VIEW rich AS SELECT name FROM players WHERE cash > 6;
DELIMITER //
CREATE TRIGGER no_debt BEFORE INSERT ON players FOR EACH ROW BEGIN IF NEW.cash < 0 THEN SET NEW.cash = 0; END IF; END//
CREATE PROCEDURE pay(IN who INT) BEGIN UPDATE players SET cash = cash + 1 WHERE id = who; END//
DELIMITER ;
CREATE EVENT wages ON SCHEDULE EVERY 1 DAY DO UPDATE players SET cash = cash + 1;
"""

    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="forge-test-"))
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        cls.s = cls.dir / "my city"
        (cls.s / "resources").mkdir(parents=True)
        (cls.s / "server.cfg").write_text("exec secrets.cfg\n")
        (cls.s / "secrets.cfg").write_text('sv_licenseKey ""\nset mysql_connection_string ""\n')
        run("db", "start", cls.s, "--port", free_port(), code=0)
        cls.addClassCleanup(run, "db", "stop", cls.s)
        cls.who = database._login_here(cls.s)
        (cls.dir / "make.sql").write_text(cls.SQL, encoding="utf-8")
        database.source(cls.who, cls.dir / "make.sql")

    def rows(self, who) -> list:
        return database._rows(who, "SELECT name, HEX(face) AS face, cash FROM players ORDER BY id")[0]

    def objects(self, who) -> set:
        return {
            x["n"]
            for part in database._rows(
                who,
                """SELECT TRIGGER_NAME AS n FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE()
            UNION ALL SELECT ROUTINE_NAME FROM information_schema.ROUTINES WHERE ROUTINE_SCHEMA = DATABASE()
            UNION ALL SELECT EVENT_NAME FROM information_schema.EVENTS WHERE EVENT_SCHEMA = DATABASE()
            UNION ALL SELECT TABLE_NAME FROM information_schema.VIEWS WHERE TABLE_SCHEMA = DATABASE()""",
            )
            for x in part
        }

    def test_everything_comes_back(self):
        rows, objects = self.rows(self.who), self.objects(self.who)
        self.assertEqual({"no_debt", "pay", "wages", "rich"}, objects)
        d = run("server", "backup", self.s, "--out", self.dir / "out", code=0)
        self.assertEqual(2, len(d["proven"]), "read back, and loaded into an empty database")
        self.assertIn("old_log", d["watch"])
        self.assertNotIn(self.who["password"], json.dumps(d))

        damaged = {"old_log": 1, "players": 1, "later": 0}
        database._rows(self.who, "DROP TABLE cars; DELETE FROM players WHERE id = 1; DROP VIEW rich; DROP PROCEDURE pay; CREATE TABLE later (id INT)")
        got = run("server", "restore", self.s, "--from", d["zip"], code=0)
        self.assertIn("3 tables, 4 rows", got["proven"])
        self.assertEqual((rows, objects), (self.rows(self.who), self.objects(self.who)))
        self.assertNotIn("later", database.contents(self.who)["tables"])

        run("server", "restore", self.s, "--undo", code=0)
        self.assertEqual(damaged, database.contents(self.who)["tables"])

        bad = self.dir / "bad.zip"  # the files are fine, the SQL stops half way
        with zipfile.ZipFile(d["zip"]) as a, zipfile.ZipFile(bad, "w") as b:
            for n in a.namelist():
                b.writestr(n, b"DROP TABLE IF EXISTS players;\nCREATE TABLE half (id INT);\nSELECT boom;\n" if n == "database.sql" else a.read(n))
        (self.s / "server.cfg").write_text("exec secrets.cfg\n# today\n")
        self.assertIn("refused", run("server", "restore", self.s, "--from", bad, code=2)["error"])
        self.assertEqual(damaged, database.contents(self.who)["tables"], "the database of today is back")
        self.assertIn("# today", (self.s / "server.cfg").read_text(), "and so are the files")

        copy = self.dir / "copy"
        try:
            run("server", "restore", copy, "--from", d["zip"], code=0)
            there = database._login_here(copy)
            self.assertNotEqual(self.who["port"], there["port"], "the first server keeps its port")
            self.assertEqual((rows, objects), (self.rows(there), self.objects(there)))
        finally:
            run("db", "stop", copy)

    def test_migrate_status_asks_the_server(self):
        res = self.dir / "shop"
        res.mkdir()
        (res / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\n")
        run("recipe", "migrations", "--into", res, code=0)
        self.assertEqual(
            {"0001_init": "waits for the next start"},
            run("migrate", "status", res, "--server", self.s, code=0)["files"],
            "the table is not there yet",
        )
        made = re.search(r"CREATE TABLE IF NOT EXISTS shop_migrations.*?utf8mb4", (res / "server/migrate.lua").read_text(encoding="utf-8"), re.S)[0]
        self.addCleanup(database._rows, self.who, "DROP TABLE shop_migrations")
        whole = migrate.checksum(";".join(s for _, s in migrate.split((res / "migrations/0001_init.sql").read_text(encoding="utf-8"))))
        database._rows(self.who, f"{made}; INSERT INTO shop_migrations VALUES ('0001_init', 0, '{whole}', '2026-12-24 10:00:00')")
        self.assertEqual({"0001_init": "done 2026-12-24 10:00:00"}, run("migrate", "status", res, "--server", self.s, code=0)["files"])


@unittest.skipUnless(os.name == "nt", "a script for Windows")
class Daily(Temp):
    def test_the_script_makes_a_backup(self):
        server, out = self.dir / "my server", self.dir / "100% safe"
        self.write("my server/server.cfg", "sv_hostname 'x'\n")
        self.write("my server/resources/a/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        d = run("server", "backup", server, "--without", "database", "--out", out, "--keep", 2, "--daily", "05:00", code=0)
        self.assertEqual([], list(out.glob("*.zip")), "it makes none itself")
        self.assertIn("/st 05:00 /tr", d["a_person_must"][1])

        def go():
            return subprocess.run(["cmd", "/c", d["script"]], capture_output=True, cwd=self.dir, timeout=120).returncode, (out / "backup.log").read_text("utf-8", "replace")

        code, log = go()
        self.assertEqual((0, 1), (code, len(list(out.glob("*.zip")))), log)
        self.assertIn('"ok":true', log)
        shutil.rmtree(server)
        code, log = go()
        self.assertEqual(2, code, log)
        self.assertIn("FAILED with exit code 2", log)

    def test_bad_input(self):
        self.write("s/server.cfg", "sv_hostname 'x'\n")
        for more, what in ((["5 am"], "no time"), (["05:00"], "needs the folder"), (["05:00", "--out", self.dir / "s/b"], "inside the server")):
            self.assertIn(what, run("server", "backup", self.dir / "s", "--daily", *more, code=2)["error"])


class Linux(Temp):
    def test_the_files(self):
        d = run("server", "linux", "--out", self.dir / "deploy", code=0)
        self.assertIn("not run", d["not_checked"])
        for name in host.FILES:
            text = (self.dir / "deploy" / name).read_bytes().decode()
            self.assertNotIn("\r", text)
            unit = configparser.ConfigParser(interpolation=None)
            unit.read_string(text)
            self.assertTrue(unit["Unit"]["description"])
        self.assertIn("already has", run("server", "linux", "--out", self.dir / "deploy", code=2)["error"])
        self.assertIn("--out", run("server", "linux", code=2)["fix"])

    def test_the_command_in_the_service_works(self):
        self.write("data/server.cfg", "")
        self.write("tx/admins.json", "[]")
        words = re.search(r"^ExecStart=\S+ (.*)$", host.FILES["fivem-backup.service"], re.M)[1]
        for there, here in (("/srv/fivem/data", "data"), ("/srv/fivem/txData", "tx"), ("/srv/fivem-backups", "out")):
            self.assertIn(there, words)
            words = words.replace(there, here)
        with contextlib.chdir(self.dir) if hasattr(contextlib, "chdir") else self.skipTest("Python 3.11"):
            self.assertEqual(["admins.json"], run(*words.split(), code=0)["txadmin"])


# ---- migrations ------------------------------------------------------------------------------------------------------------------------


class Migrations(Temp):
    TABLE = "CREATE TABLE shop_cars (id INT NOT NULL PRIMARY KEY, name VARCHAR(20) NULL) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;\n"

    def shop(self, *files: str) -> Path:
        """A resource with the runner of the recipe and these files as 0001_step, 0002_step and so on."""
        shutil.rmtree(self.dir / "shop", ignore_errors=True)
        res = self.resource("shop", {"server.lua": "CreateThread(function() Migrate.await() end)\n"})
        run("recipe", "migrations", "--into", res, code=0)
        if files:
            (res / "migrations/0001_init.sql").unlink()
            names = [f"{i:04}_step" for i in range(1, len(files) + 1)]
            for name, text in zip(names, files, strict=True):
                (res / f"migrations/{name}.sql").write_bytes(text.encode())
            (res / "server/migrations.lua").write_text("Migrate.up({\n" + "".join(f"    '{n}',\n" for n in names) + "})\n")
        return res

    def rules(self, res: Path) -> dict[str, str]:
        """{rule: place} of what `check` says about the migrations."""
        return {f["rule"]: f["at"] for f in run("check", res, code=None)["findings"] if f["rule"].startswith("MIGRATION")}

    def test_the_recipe_knows_the_same_answers(self):
        lua = (TEMPLATES / "_parts/migrations/files/server/migrate.lua").read_text(encoding="utf-8")
        for name, here in (("THERE", migrate.THERE), ("RENAMED", migrate.RENAMED)):
            body = re.search(rf"local {name} <const> = \{{(.*?)\}}", lua, re.S)[1]
            self.assertEqual(here, tuple(a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", body)))

    @needs("sim")
    def test_the_runner_splits_and_counts_the_same(self):
        """What the Lua of the recipe writes into its table is what `migrate status` computes in Python."""
        rows = (
            "\ufeff-- a remark; with a semicolon\r\nINSERT INTO shop_cars VALUES (1, 'a;b');\r\n\r\n"
            "/* one\n two; */ INSERT  INTO\tshop_cars\n VALUES (2, 'it''s -- \U0001f600');\n"
            "# last\nUPDATE shop_cars SET name = \"x\\\"; y\" WHERE id = 1; INSERT INTO shop_cars VALUES (3, 'a\\\\'), (4, '/* no */  #');;\n"
            "ALTER TABLE shop_cars ADD COLUMN `fuel` INT/**/NULL"
        )
        res = self.shop(self.TABLE, rows)
        wanted = []
        for i, text in enumerate((self.TABLE, rows), 1):
            parts = [s for _, s in migrate.split(text.lstrip("\ufeff"))]
            wanted += [(f"{i:04}_step", n, migrate.checksum(s)) for n, s in enumerate([";".join(parts), *parts])]
        self.assertEqual(8, len(wanted))
        (res / "tests/migrations_spec.lua").unlink()
        lines = "".join(f"        expect(rows[{i}]):has({{ file = '{f}', step = {n}, checksum = '{c}' }})\n" for i, (f, n, c) in enumerate(wanted, 1))
        (res / "tests/same_spec.lua").write_text(
            "describe('same', function()\n    it('counts', function()\n        local sim = Sim.new()\n        sim:advance(3000)\n"
            "        local rows = sim:sql('SELECT file, step, checksum FROM shop_migrations ORDER BY file, step')\n"
            f"        expect(#rows):is({len(wanted)})\n{lines}    end)\nend)\n",
            encoding="utf-8",
        )
        run("test", res, code=0)

    def test_every_finding(self):
        bad = {
            "MIGRATION-BODY": "CREATE TRIGGER t BEFORE INSERT ON shop_cars FOR EACH ROW BEGIN SET NEW.id = 1; END;",
            "MIGRATION-DATABASE": "USE my_server;",
            "MIGRATION-CONNECTION": "SET foreign_key_checks = 0;",
            "MIGRATION-EXPORT": "/*!40101 SET NAMES utf8 */;",
            "MIGRATION-ENGINE": "CREATE TABLE b (id INT) ENGINE = MyISAM DEFAULT CHARSET = utf8mb4;",
            "MIGRATION-CHARSET": "CREATE TABLE b (id INT);",
            "MIGRATION-DIALECT": "ALTER TABLE shop_cars ADD COLUMN IF NOT EXISTS fuel INT NULL;",
            "MIGRATION-UNNAMED": "ALTER TABLE shop_cars ADD INDEX (name);",
            "MIGRATION-SELECT": "CREATE TABLE b CHARSET = utf8mb4 SELECT * FROM shop_cars;",
            "MIGRATION-LOSS": "ALTER TABLE shop_cars DROP COLUMN name;",
            "MIGRATION-QUESTION": "INSERT INTO shop_cars VALUES (1, 'why?');",
        }
        self.assertEqual({r[0] for r in migrate.RULES}, set(bad) - {"MIGRATION-QUESTION"}, "a rule without a case")
        res = self.shop(self.TABLE, "SELECT 1")
        file = res / "migrations/0002_step.sql"
        for rule, sql in bad.items():
            with self.subTest(rule):
                file.write_text("-- first\n" + sql + "\n")
                found, _ = migrate.static(migrate.Plan(res))
                self.assertIn((rule, 2), {(f["rule"], f["line"]) for f in found})
                if rule == "MIGRATION-LOSS":
                    self.assertNotIn(rule, self.rules(res), "`check` leaves out what is only a remark")
                    continue
                self.assertTrue(self.rules(res)[rule].endswith("0002_step.sql:2"))
                file.write_text(f"-- forge: ignore {rule}\n" + sql + "\n")
                self.assertNotIn(rule, self.rules(res), "a remark in the .sql file silences it")
        for text in ("INSERT INTO shop_cars VALUES ('open);", "-- nothing\n"):
            file.write_text(text)
            self.assertIn("MIGRATION-FILE", self.rules(res))

    def test_good_files_are_quiet(self):
        res = self.shop(
            self.TABLE,
            "ALTER TABLE shop_cars ADD COLUMN fuel INT NOT NULL DEFAULT 100, ADD INDEX idx_name (name);\n"
            "UPDATE shop_cars SET fuel = 50 WHERE id = 1;\n"
            "INSERT INTO shop_cars (id, name) VALUES (9, 'USE x; DROP y');",
        )
        self.assertEqual({}, self.rules(res))
        self.assertEqual(([], []), (migrate.static(migrate.Plan(res))[0], migrate.static(migrate.Plan(self.shop()))[0]))

    def test_list_and_files_must_fit(self):
        res = self.shop(self.TABLE, "UPDATE shop_cars SET id = 1;")
        (res / "migrations/fuel.sql").write_text("UPDATE shop_cars SET id = 2;\n")
        (res / "server/migrations.lua").write_text("Migrate.up({ '0003_gone', '0002_step', '0001_step' })\n")
        said = json.dumps(run("migrate", "check", res, code=1)["findings"])
        for word in ("0003_gone.sql is not there", "never runs", "not in the order", "does not say its place"):
            self.assertIn(word, said)

    def verdicts(self) -> str:
        res = self.shop(
            self.TABLE,
            "ALTER TABLE shop_cars ADD COLUMN fuel INT NULL;\nALTER TABLE shop_cars RENAME COLUMN name TO label;\n"
            "DROP TABLE missing;\nINSERT INTO shop_cars (nope) VALUES (1);",
        )
        d = run("migrate", "check", res, code=1)
        self.assertEqual([3, 4], [f["line"] for f in d["findings"]["items"] if f["rule"] == "MIGRATION-FAILS"], d)
        d = run(
            "migrate",
            "check",
            self.shop(self.TABLE, "ALTER TABLE shop_cars ADD COLUMN fuel INT NULL;\nALTER TABLE shop_cars RENAME COLUMN name TO label;\n"),
            code=0,
        )
        self.assertIn("second time", d["after_a_crash"])
        res = self.shop(
            "CREATE TABLE shop_jobs (id INT, CONSTRAINT fk FOREIGN KEY (id) REFERENCES jobs (id)) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4;\n"
            "INSERT INTO jobs VALUES (1);"
        )
        self.assertIn("--schema", json.dumps(run("migrate", "check", res, code=1)["findings"]))
        base = self.write("jobs.sql", "CREATE TABLE jobs (id INT NOT NULL PRIMARY KEY) ENGINE = InnoDB;\n")
        run("migrate", "check", res, "--schema", base, code=0)
        return d["engine"]

    @needs("sim")
    def test_verdicts_of_the_simulator(self):
        with mock.patch.object(database, "probe", return_value={"ready": False}):
            self.assertIn("dialect", self.verdicts())

    @needs("mariadb")
    def test_verdicts_of_mariadb(self):
        self.assertIn("MariaDB", self.verdicts())

    def test_new(self):
        res = self.shop(self.TABLE)
        d = run("migrate", "new", res, "Add", "fuel!", "--sql", "ALTER TABLE shop_cars ADD COLUMN fuel INT NULL", code=0)
        self.assertTrue(d["file"].endswith("0002_add_fuel.sql"))
        self.assertIn("'0001_step',\n    '0002_add_fuel',\n", (res / "server/migrations.lua").read_text())
        self.assertIn("write", run("migrate", "new", res, "later", code=0))
        self.assertIn("MIGRATION-FILE", self.rules(res), "an empty file stops the runner, so it is named")
        for text, wanted in (
            ("Migrate.up({})", "{ '0004_x' }"),
            ("Migrate.up({ 'a' })", "{ 'a', '0004_x' }"),
            ("Migrate.up({\n  'a' -- last\n})", "{\n  'a', -- last\n  '0004_x',\n}"),
        ):
            with self.subTest(text):
                (res / "server/migrations.lua").write_text(text + "\n")
                run("migrate", "new", res, "x", code=0)
                self.assertIn(wanted, (res / "server/migrations.lua").read_text())
                (res / "migrations/0004_x.sql").unlink()
        self.assertIn("next", run("migrate", "new", res, "!!", code=2))
        self.assertIn("no statement", run("migrate", "new", res, "y", "--sql", " ; -- x", code=2)["error"])

    def test_wrong_input(self):
        plain = self.resource("plain", {"server.lua": "print(1)\n"})
        self.assertIn("recipe migrations --into", run("migrate", "check", plain, code=2)["next"])
        self.assertIn("no such folder", run("migrate", "check", self.dir / "gone", code=2)["error"])
        self.assertIn("not a resource", run("migrate", "check", self.dir, code=2)["error"])
        run("migrate", "status", self.shop(), "--server", self.dir / "gone", code=2)

    def test_status(self):
        res = self.shop(
            self.TABLE, "UPDATE shop_cars SET id = 1;\nUPDATE shop_cars SET id = 2;", "UPDATE shop_cars SET id = 3;", "UPDATE shop_cars SET id = 4;"
        )
        self.write("srv/server.cfg", "")
        ran = lambda f, step, sql: {"file": f, "step": str(step), "checksum": migrate.checksum(sql), "at": "2026-12-24 10:00:00"}
        table = migrate.split(self.TABLE)[0][1]
        rows = [
            ran("0001_step", 0, table),
            ran("0001_step", 1, table),
            ran("0002_step", 1, "UPDATE shop_cars SET id = 1"),
            ran("0003_step", 0, "UPDATE shop_cars SET id = 9"),
            ran("0003_step", 1, "UPDATE shop_cars SET id = 9"),
            ran("0009_later", 0, "x"),
        ]
        with mock.patch.object(database, "_login_here", return_value={}), mock.patch.object(database, "_rows", side_effect=[[[{"x": "1"}]], [rows]]):
            d = run("migrate", "status", res, "--server", self.dir / "srv", code=1)
        self.assertEqual(
            {
                "0001_step": "done 2026-12-24 10:00:00",
                "0002_step": "stopped after statement 1 of 2",
                "0003_step": "edited after it ran",
                "0004_step": "waits for the next start",
            },
            d["files"],
        )
        self.assertEqual(["0009_later"], d["not_in_this_version"])

    def test_the_template_of_the_framework_is_understood(self):
        run("new", "framework", "core", "--in", self.dir, code=0)
        made = next(p for p in self.dir.rglob("migrations") if p.is_dir()).parent
        self.assertGreater(run("migrate", "check", made, code=0)["statements"], 3)


if __name__ == "__main__":
    unittest.main()

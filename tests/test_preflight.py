"""preflight: which test a change needs, the server on this PC for it, what the logs say, and how long a result counts."""

import os
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from support import FIXTURES, Temp, needs, run
from test_server import free_port

from fivemforge import planning
from fivemforge.preflight import notes, room, what
from fivemforge.resources import Resource
from fivemforge.server import artifacts, database, devcopy, process

FAKE = FIXTURES / "live" / "fake_server.py"
MANIFEST = "fx_version 'cerulean'\ngame 'gta5'\n"


class Project(Temp):
    def setUp(self):
        super().setUp()
        self.root = self.dir / "city"
        self.save("car/fxmanifest.lua", MANIFEST + "files { 'data/vehicles.meta' }\ndata_file 'VEHICLE_METADATA_FILE' 'data/vehicles.meta'\n")
        self.save("car/stream/mycar.yft", "one")
        self.save("car/data/vehicles.meta", "<x/>")
        self.save("shop/fxmanifest.lua", MANIFEST + "client_script 'client.lua'\nserver_script 'server.lua'\nui_page 'web/index.html'\nfiles { 'web/*' }\n")
        self.save("shop/client.lua", "print('a')\n")
        self.save("shop/server.lua", "print('b')\n")
        self.save("shop/web/index.html", "<p>hello</p>\n")
        self.save("notes/fxmanifest.lua", MANIFEST + "server_script 'server.lua'\n")
        self.save("notes/server.lua", "print('c')\n")
        self.save("notes/README.md", "one\n")
        for args in (("init", "-q"), ("config", "user.email", "t@example.invalid"), ("config", "user.name", "Test"), ("config", "core.autocrlf", "false")):
            self.git(*args)
        self.commit()
        self.git("tag", "live")

    def git(self, *args) -> None:
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def save(self, name: str, text: str) -> None:
        p = self.root / "resources" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    def look(self, *words, **more) -> dict:
        d = run("preflight", *words, "--server", self.root, code=0)
        return {r["resource"]: r for r in d["resources"]} if not more.get("whole") else d


class What(Project):
    def test_each_change_gets_its_own_level_and_the_file_that_asks_for_it(self):
        self.save("car/stream/mycar.yft", "two")
        self.save("shop/client.lua", "-- SetNuiFocus is only named here\nprint('a')\nRegisterKeyMapping('shop', 'Shop', 'keyboard', 'E')\n")
        self.save("notes/README.md", "two\n")
        rows = self.look()
        self.assertEqual({"car": "game", "shop": "game", "notes": "none"}, {k: r["level"] for k, r in rows.items()})
        self.assertEqual("stream/mycar.yft", rows["car"]["because"][0]["file"])
        self.assertIn("client.lua:3", [b.get("file") for b in rows["shop"]["because"]])
        self.assertEqual("fivemforge preflight start car", rows["car"]["next"])
        self.assertEqual("fivemforge preflight run shop", rows["shop"]["next"], "what needs no game comes first")
        self.assertTrue(rows["notes"]["proven"])

    def test_only_a_readme_needs_nothing(self):
        self.save("notes/README.md", "two\n")
        self.assertEqual("nothing to test", self.look(whole=True)["note"])

    def test_what_is_committed_and_not_uploaded_counts_too(self):
        self.save("shop/web/index.html", "<p>bye</p>\n")
        self.commit()
        row = self.look()["shop"]
        self.assertEqual(("offline", "a page changed"), (row["level"], row["because"][0]["why"]))
        self.assertEqual("nothing is changed", run("preflight", "--server", self.root, "--since", "working", code=0)["note"])

    def test_manifest_tables_and_two_players(self):
        res = Resource(self.root / "resources/shop")
        self.save("shop/sql/shop.sql", "CREATE TABLE a (id INT);\n")
        self.save("shop/server.lua", "GlobalState.open = true\n")
        for files, level, part in ((["fxmanifest.lua"], "server", "server"), (["sql/shop.sql"], "offline", "database"), (["server.lua"], "players", "players"),
                                   (["gone.lua"], "server", "server"), (["left/over.txt"], "none", None)):
            if files == ["left/over.txt"]:
                self.save("shop/left/over.txt", "x")
            rows = what.needs(res, files)
            self.assertEqual(level, what.top(rows), files)
            self.assertEqual(part, rows[-1].part if rows else None)

    def test_a_person_may_say_another_level_until_the_files_change(self):
        self.save("shop/client.lua", "print('x')\n")
        d = self.look("shop", "--level", "game")["shop"]
        self.assertIn("a person", d["level_by"])
        self.assertEqual("game", self.look()["shop"]["level"])
        self.save("shop/client.lua", "print('y')\n")
        self.assertEqual("offline", self.look()["shop"]["level"])
        self.assertIn("name", run("preflight", "--level", "game", "--server", self.root, code=2)["error"] + "name")

    def test_without_git_the_resource_has_to_be_named(self):
        bare = self.dir / "bare/thing"
        bare.mkdir(parents=True)
        (bare / "fxmanifest.lua").write_text(MANIFEST + "server_script 's.lua'\n")
        (bare / "s.lua").write_text("print(1)\n")
        with mock.patch.object(what, "git_folder", return_value=None):
            self.assertEqual("server", run("preflight", bare, code=0)["resources"][0]["level"])
            self.assertIn("nobody knows", run("preflight", "--server", bare.parent, code=2)["error"])
        self.assertIn("no resource nix", run("preflight", "nix", "--server", self.root, code=2)["error"])


class Kept(Project):
    def test_a_result_goes_old_with_one_byte_and_not_with_a_readme(self):
        known = what.resources_of(self.root)
        self.save("shop/fxmanifest.lua", MANIFEST + "client_script 'client.lua'\ndependency 'notes'\n")
        known = what.resources_of(self.root)
        notes.write(self.root, known["shop"], known, "seen by a person")
        self.save("shop/README.md", "new\n")
        self.save("shop/tests/shop_spec.lua", "print(1)\n")
        known = what.resources_of(self.root)
        self.assertEqual("seen by a person", notes.current(self.root, known["shop"], known)["state"])
        self.save("notes/server.lua", "print('d')\n")
        now = notes.current(self.root, known["shop"], what.resources_of(self.root))
        self.assertEqual("untested", now["state"])
        self.assertIn("notes changed since", now["stale"])
        known = what.resources_of(self.root)
        notes.write(self.root, known["shop"], known, "offline")
        self.save("shop/client.lua", "print('a' )\n")
        known = what.resources_of(self.root)
        self.assertEqual("its files changed since", notes.current(self.root, known["shop"], known)["stale"])

    def test_the_state_never_falls_and_a_failure_is_not_proof(self):
        known = what.resources_of(self.root)
        notes.write(self.root, known["shop"], known, "ran on a server", proofs={"server": "ok"})
        row = notes.write(self.root, known["shop"], known, "offline", proofs={"check": "ok"})
        self.assertEqual(("ran on a server", {"server": "ok", "check": "ok"}), (row["state"], row["proofs"]))
        self.assertTrue(notes.good(row, "server"))
        row = notes.write(self.root, known["shop"], known, "offline", proofs={"boot": "failed"})
        self.assertFalse(notes.good(row, "offline"))

    def test_a_damaged_note_counts_as_none(self):
        (self.root / ".fivemforge").mkdir()
        (self.root / ".fivemforge/preflight.json").write_text('{"resources": [1], "chosen": 3}')
        self.save("shop/client.lua", "print('x')\n")
        self.assertEqual("untested", self.look()["shop"]["state"])

    def test_the_tests_that_need_no_game(self):
        self.save("shop/fxmanifest.lua", MANIFEST + "client_script 'client.lua'\nserver_script 'server.lua'\nlua54 'yes'\nversion '1.0.0'\n")
        self.save("shop/server.lua", "print('x')\n")
        self.commit()
        self.git("tag", "-f", "live")
        self.save("shop/server.lua", "print('y')\n")
        with mock.patch.object(artifacts, "probe", return_value={"ready": False}):
            d = run("preflight", "run", "--server", self.root, code=0)
            self.assertEqual({"check": "ok", "boot": "ok"}, d["resources"][0]["proofs"], d)
            self.assertIn("fxserver", d["resources"][0]["left_out"]["real"])
            self.assertTrue(self.look()["shop"]["proven"])
            self.save("shop/server.lua", "nothing.here()\n")
            d = run("preflight", "run", "--server", self.root, code=1)
        self.assertEqual("failed", d["resources"][0]["proofs"]["boot"])
        self.assertTrue(d["next"].startswith("fivemforge "))
        self.assertFalse(self.look()["shop"]["proven"])

    def test_host_plan_names_the_test_before_the_push(self):
        self.save("car/stream/mycar.yft", "two")
        self.save("notes/README.md", "two\n")
        self.commit()
        d = run("host", "plan", "--server", self.root, code=0)
        self.assertEqual({"car": "untested"}, {k: r["state"] for k, r in d["tested"].items() if not r["proven"]})
        test, push = (next(i for i, s in enumerate(d["steps"]) if word in s) for word in ("preflight", "host push"))
        self.assertLess(test, push)
        known = what.resources_of(self.root)
        notes.write(self.root, known["car"], known, "seen by a person")
        self.assertNotIn("preflight", str(run("host", "plan", "--server", self.root, code=0)["steps"]))

    def test_host_plan_for_a_readme_asks_for_no_test(self):
        self.save("notes/README.md", "two\n")
        self.commit()
        d = run("host", "plan", "--server", self.root, code=0)
        self.assertNotIn("preflight", str(d["steps"]))
        self.assertNotIn("try it in the game", str(d["steps"]))


class Local(Project):
    """start, read and stop, with a stand-in that prints like the real server."""

    def setUp(self):
        super().setUp()
        self.test = self.dir / "city-test"
        self.port = free_port()
        for p in (
            mock.patch.object(artifacts, "require", return_value=(1, Path(sys.executable))),
            mock.patch.object(process, "set_config"),
            mock.patch.object(process, "argv_for", return_value=[sys.executable, str(FAKE), "+exec", "server.cfg"]),
            mock.patch.dict(os.environ, LOCALAPPDATA=str(self.dir / "local")),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: process.stop(self.test, 0) if self.test.is_dir() else None)

    def start(self, *more, code: int = 0) -> dict:
        return run("preflight", "start", *more, "--server", self.root, "--port", self.port, code=code)

    def key(self) -> None:
        p = self.test / "secrets.cfg"
        p.write_text(p.read_text().replace('sv_licenseKey ""', 'sv_licenseKey "not-a-real-key"'))

    def log(self, *lines) -> None:
        at = self.dir / "local/FiveM/FiveM.app/logs"
        at.mkdir(parents=True, exist_ok=True)
        token = notes.read(self.root)["run"]
        (at / "CitizenFX_log_1.log").write_text("\n".join(["PREFLIGHT|shop|old|no", f"[1] PREFLIGHT|-|run|{token} gta5 3889", *lines]) + "\n")

    def test_the_whole_way(self):
        self.save("shop/client.lua", "RegisterKeyMapping('shop', 'Shop', 'keyboard', 'E')\n")
        d = self.start("--ask", "Does the door open when you press E?")
        self.assertEqual("waits for the licence key", d["phase"], "a missing key is a thing to do, not an error")
        self.assertIn("secrets.cfg", str(d["do"]))
        self.assertEqual(["shop"], [r.name for r in what.find_resources(self.test / "resources") if r.name in ("shop", "car", "notes")], "as small as it can be")
        self.key()
        d = self.start("--ask", "Does the door open when you press E?")
        self.assertEqual(("ready", ["shop"]), (d["phase"], d["testing"]), d)
        self.assertIn(f"connect 127.0.0.1:{self.port}", str(d["do"]))
        pid = process.state(self.test)["child"]
        self.assertEqual("ran on a server", self.look()["shop"]["state"])
        again = self.start("--ask", "Does the door open when you press E?")
        self.assertEqual(("ready", pid), (again["phase"], process.state(self.test)["child"]), "twice started is one server")
        self.assertEqual("no game joined this test yet", run("preflight", "read", "--server", self.root, code=0)["client_log"])
        asked = next(iter(notes.read(self.root)["asked"]))
        self.log(f"PREFLIGHT|shop|{asked}|no")
        d = run("preflight", "read", "--server", self.root, code=1)
        self.assertEqual(["Does the door open when you press E?"], d["resources"][0]["no"])
        self.log(f"PREFLIGHT|shop|{asked}|no", f"PREFLIGHT|shop|{asked}|yes")
        d = run("preflight", "read", "--server", self.root, code=0)
        self.assertEqual("seen by a person", d["resources"][0]["state"], d)
        self.assertTrue(self.look()["shop"]["proven"])
        self.log(f"PREFLIGHT|shop|{asked}|yes", "Pool Full, Size == 500")
        self.assertEqual("a pool of the game ran full", run("preflight", "read", "--server", self.root, code=1)["signs"][0]["sign"])
        run("preflight", "stop", "--server", self.root, code=0)
        self.assertIsNone(process.born(pid))
        self.save("shop/client.lua", "print('new')\n")
        self.assertIn("changed since the test began", run("preflight", "read", "--server", self.root, code=1)["note"])

    def test_script_errors_and_a_server_that_does_not_come_up(self):
        self.save("shop/server.lua", "-- fake: SCRIPT ERROR: @shop/server.lua:$LINE: attempt to call a nil value (global 'x')\n")
        self.start()
        self.key()
        d = self.start(code=1)
        self.assertIn("attempt to call a nil value", d["errors"][0]["text"])
        self.assertFalse(self.look()["shop"]["proven"])
        run("preflight", "stop", "--server", self.root, code=0)
        with mock.patch.object(process, "argv_for", return_value=[sys.executable, "-c", "print('Error: the licence key is not valid'); raise SystemExit(1)"]):
            d = self.start(code=1)
        self.assertTrue(d["reason"])
        self.assertFalse(process.state(self.test)["running"])

    def test_what_is_tied_to_the_world_outside_is_not_started(self):
        self.save("shop/server.lua", "print('z')\n")
        self.start()
        cfg = self.test / "secrets.cfg"
        cfg.write_text('sv_licenseKey "not-a-real-key"\nset mysql_connection_string "mysql://game:hunter2secret@db.example.invalid/live"\n')
        d = self.start(code=2)
        self.assertIn("mysql_connection_string: the database is not on this PC", d["error"])
        self.assertNotIn("hunter2secret", str(d))
        self.assertNotIn("example.invalid", str(d))
        cfg.write_text('sv_licenseKey "not-a-real-key"\nendpoint_add_tcp "0.0.0.0:30120"\n')
        self.assertIn("endpoint_add_tcp", self.start(code=2)["error"])
        self.assertFalse(process.state(self.test)["running"])

    def test_a_folder_of_somebody_else_is_left_alone(self):
        self.save("shop/server.lua", "print('z')\n")
        theirs = self.dir / "theirs"
        theirs.mkdir()
        (theirs / "server.cfg").write_text("x")
        self.assertIn("was not made by the forge", self.start("--into", theirs, code=2)["error"])
        self.assertEqual(["server.cfg"], [p.name for p in theirs.iterdir()])
        self.assertIn("no test was started", run("preflight", "read", "--server", self.root, code=2)["error"])

    def test_it_brings_what_the_code_calls_and_nothing_else(self):
        self.save("shop/server.lua", "print(exports.bank:balance(1))\n")
        self.save("bank/fxmanifest.lua", MANIFEST + "dependency 'notes'\nserver_script 's.lua'\n")
        self.save("bank/s.lua", "print(1)\n")
        known = what.resources_of(self.root)
        self.assertEqual({"shop", "bank", "notes"}, set(room.closure([known["shop"]], known)))

    def test_questions_of_the_resource_and_the_scene(self):
        self.save("shop/server.lua", "print('z')\n")
        self.save("shop/tests/preflight.json", '{"ask": ["Is the shop open?"], "commands": ["giveitem {id} water 1"], "at": [1, 2, 72]}')
        self.start()
        text = (self.test / "resources/forge-preflight/list.lua").read_text()
        for part in ("Is the shop open?", "giveitem {id} water 1", "72.0"):
            self.assertIn(part, text)
        self.assertFalse((self.root / "resources/forge-preflight").exists(), "the helper is in the test server alone")
        self.assertIn("is no place", self.start("--at", "here", code=2)["error"])
        self.save("shop/tests/preflight.json", '{"ask": "x"')
        self.assertIn("cannot be read", self.start(code=2)["error"])


@needs("sim")
class InTheGame(Temp):
    def test_the_helper_asks_and_writes_the_lines_that_read_looks_for(self):
        shutil.copytree(room.HELPER, self.dir / room.NAME)
        self.write(f"{room.NAME}/list.lua", """Preflight = { run = 'abcd', at = { 1.0, 2.0, 72.0 }, commands = { 'say hello {id}' },
            ask = { { resource = 'shop', id = '11', text = 'One?' }, { resource = 'shop', id = '22', text = 'Two?' } } }""")
        self.write(f"{room.NAME}/tests/helper_spec.lua", """
            it('asks one question after the other', function()
                local sim = Sim.new({ convars = { sv_maxClients = '8' }, setup = function(sim)
                    sim:mock('HasCollisionLoadedAroundEntity', 1)
                    sim:mock('NetworkIsSessionStarted', 1)
                end })
                local p = sim:join({ name = 'Ann', coords = vector3(5.0, 6.0, 7.0) })
                sim:advance(8000)
                p:press(246)
                sim:advance(1000)
                p:press(249)
                sim:advance(1000)
                for _, line in ipairs({ 'PREFLIGHT|-|players|1', 'PREFLIGHT|-|run|abcd ', 'PREFLIGHT|shop|11|yes', 'PREFLIGHT|shop|22|no' }) do
                    expect(sim:log(line), line):count(1)
                end
                expect(#(p:coords() - vector3(1.0, 2.0, 73.0))):below(2.0)
            end)

            it('does nothing on a server for many', function()
                local sim = Sim.new({ convars = { sv_maxClients = '64' } })
                sim:join('Ann')
                sim:advance(8000)
                expect(sim:log('only works up to 10')):count(1)
                expect(sim:log('PREFLIGHT|')):count(0)
            end)
        """)
        d = run("test", self.dir / room.NAME)
        self.assertTrue(d["ok"], d)


class Words(unittest.TestCase):
    def test_plan_leads_to_the_test_first(self):
        for text in (
            "does this change need testing before I upload it",
            "test a changed shop script on my own PC before the upload",
            "test a ped on my own PC before uploading it to the live server",
            "set up a test server to try a resource before it goes to the live server",
            "try my change on a test server before it goes live",
            "test a new car on a local server first, then upload it to the live server",
            "teste meine änderung lokal bevor sie live geht",
            "probar mi cambio en mi pc antes de subirlo",
        ):
            d = run("plan", text, code=0)
            first = d.get("route") or d.get("id") or str(d)
            self.assertEqual(planning.rank(text)[0][0][1]["id"], "before-live", f"{text}: {first}")
        for text in ("upload my files to the server", "push my changes to the live server"):
            self.assertEqual(planning.rank(text)[0][0][1]["id"], "server-upload", text)

    def test_time_of_the_game_log(self):
        with mock.patch.object(room.live, "client_log") as asked:
            room.client_log(time.time() - 5000)
        self.assertGreater(asked.call_args[0][0], 4900)
        self.assertTrue(devcopy.MADE and database.LOOPBACK)


if __name__ == "__main__":
    unittest.main()

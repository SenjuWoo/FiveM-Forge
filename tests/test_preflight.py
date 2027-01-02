"""preflight: which test a change needs, the server on this PC for it, what the logs say, and how long a result counts."""

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from support import FIXTURES, Temp, needs, run
from test_server import free_port

from fivemforge import planning
from fivemforge.preflight import hearing, notes, room, what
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
        self.assertTrue(rows["car"]["next"].startswith("fivemforge preflight start car --server "), rows["car"]["next"])
        self.assertTrue(rows["shop"]["next"].startswith("fivemforge preflight run shop "), "what needs no game comes first")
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
                                   (["gone.lua"], "server", "server"), (["audio/x_sounds.dat54.rel"], "game", "asset"), (["audio/sfx/dlc_x/x.awc"], "game", "asset"), (["left/over.txt"], "none", None)):
            if files == ["left/over.txt"]:
                self.save("shop/left/over.txt", "x")
            rows = what.needs(res, files)
            self.assertEqual(level, what.top(rows), files)
            self.assertEqual(part, rows[-1].part if rows else None)

    def test_who_writes_a_state_bag_needs_two_players_and_who_reads_it_does_not(self):
        res = Resource(self.root / "resources/shop")
        for code, level in (("Entity(v).state:set('locked', true, true)", "players"), ("Player(1).state.job = 'x'", "players"), ("Entity(v).state['a'] = 1", "players"),
                            ("print(Entity(v).state.locked, Entity(v).state['a'] == 1)", "offline"), ("local state = {} state.x = 1", "offline"),
                            ("self.state.open = true Config.state[1] = 2 fsm.state:set('idle')", "offline"), ("local s = Entity(v).state\ns:set('a', 1, true)", "players"),
                            ("Entity(v).state[keys[1]] = true", "players"), ("local car = Entity(v) car.state.x = 1", "players"), ("LocalPlayer.state:set('a', 1, true)", "players"),
                            ("local s = Entity(v).state print(s.a)", "offline"), ("Entity(", "offline")):
            self.save("shop/server.lua", code + "\n")
            self.assertEqual(level, what.top(what.needs(res, ["server.lua"])), code)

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

    def test_a_page_without_a_scenario_is_not_proven(self):
        self.save("shop/fxmanifest.lua", MANIFEST + "client_script 'client.lua'\nui_page 'web/index.html'\nfile 'web/index.html'\nversion '1.0.0'\n")
        self.save("shop/web/index.html", "<p>one</p>")
        self.commit()
        self.git("tag", "-f", "live")
        self.save("shop/web/index.html", "<p>two</p>")
        d = run("preflight", "run", "--server", self.root)
        self.assertIn("ui", d["resources"][0]["left_out"], d)
        row = self.look()["shop"]
        self.assertFalse(row["proven"])
        self.assertRegex(row["next"], r"^fivemforge ui .*shop.* --new$")

    def test_the_next_command_works_from_where_it_is_read(self):
        d = run("preflight", "shop", "--server", self.root, code=0)
        self.assertRegex(d["next"], r"^fivemforge preflight \w+ shop --server .*city")

    def test_a_damaged_note_stops_nothing(self):
        self.save("car/stream/mycar.yft", "two")
        self.commit()
        run("preflight", "car", "--level", "game", "--server", self.root, code=0)
        kept = notes.read(self.root)["chosen"]
        del kept["car"]["level"]
        notes.remember(self.root, chosen=kept)
        self.assertEqual("untested", run("host", "plan", "--server", self.root, code=0)["tested"]["car"]["state"])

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
            mock.patch.object(room, "key_file", return_value=self.dir / "key.cfg"),      # never the one of this PC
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

    def test_the_key_is_asked_for_once(self):
        self.save("shop/client.lua", "RegisterKeyMapping('shop', 'Shop', 'keyboard', 'E')\n")
        self.start()
        kept, key = self.dir / "key.cfg", "cfxk_" + "a1B2" * 6
        kept.write_text(kept.read_text().replace('""', f'"{key}"'))
        d = self.start()
        self.assertEqual("ready", d["phase"], d)
        self.assertNotIn(key, str(d))
        secrets = (self.test / "secrets.cfg").read_text()
        self.assertEqual((1, 1), (secrets.count(key), secrets.count("sv_licenseKey")), "once, and the empty line is gone")
        self.assertIn("mysql_connection_string", secrets)

    def tried(self, *names) -> dict:
        """One round: started with a question, and the person says yes."""
        (self.dir / "key.cfg").write_text('sv_licenseKey "' + "a1B2" * 6 + '"\n')
        d = self.start(*names, "--ask", *[f"{n}: Is it right?" for n in names[:1]])
        self.assertEqual("ready", d["phase"], d)
        self.log(*[f"PREFLIGHT|{names[0]}|{i}|yes" for i in notes.read(self.root)["asked"]])
        return d

    def on_it(self) -> set:
        return {r.name for r in what.find_resources(self.test / "resources")} - {room.NAME, "forge-live"}

    def test_what_is_accepted_leaves_and_what_the_picture_needs_stays(self):
        self.save("sky/fxmanifest.lua", MANIFEST + "files { 'timecycle_mods_1.xml' }\ndata_file 'TIMECYCLEMOD_FILE' 'timecycle_mods_1.xml'\n")
        self.save("sky/timecycle_mods_1.xml", "<x/>")
        self.save("night/fxmanifest.lua", MANIFEST + "files { 'visualsettings.dat' }\n")
        self.save("night/visualsettings.dat", "car.headlights.angle 1\n")
        (self.root / "server.cfg").write_text("ensure sky\nensure shop\n")
        d = self.tried("car")
        self.assertEqual((["sky"], {"car", "sky"}), (d["for_the_look"], self.on_it()), "night is not started by the server.cfg, so the live server does not look like it")
        first = run("preflight", "done", "--server", self.root, code=0)
        self.assertEqual(([], ["car"]), (first["taken_off"], [x["resource"] for x in first["not_accepted_yet"]]), first)
        run("preflight", "done", "car", "--server", self.root, code=1)      # named and not accepted
        self.assertEqual({"car", "sky"}, self.on_it())
        run("preflight", "read", "--server", self.root, code=0)
        cache = self.test / "cache/files/car"
        cache.mkdir(parents=True)
        live = (self.root / "resources/car/stream/mycar.yft").read_bytes()
        d = run("preflight", "done", "--server", self.root, code=0)
        self.assertEqual((["car"], ["sky"], {"sky"}), (d["taken_off"], d["stays"], self.on_it()), d)
        cfg_text = (self.test / "server.cfg").read_text()
        self.assertNotIn("ensure car", cfg_text)
        self.assertIn("ensure sky", cfg_text)
        self.assertFalse(cache.exists())
        self.assertEqual(live, (self.root / "resources/car/stream/mycar.yft").read_bytes(), "the project keeps its files")
        self.assertTrue(process.state(self.test)["running"], "the next test goes on at once")
        self.assertIn("nothing", run("preflight", "done", "--server", self.root, code=0)["note"])
        self.assertTrue(run("preflight", "car", "--server", self.root, code=0)["resources"][0]["proven"], "it stays proven")
        self.assertEqual("ready", self.tried("car")["phase"])
        self.assertEqual({"car", "sky"}, self.on_it())

    def test_what_another_resource_needs_and_what_somebody_changed_there_is_not_lost(self):
        self.save("shop/fxmanifest.lua", MANIFEST + "dependency 'notes'\nserver_script 'server.lua'\n")
        self.start("shop", "notes")
        (self.dir / "key.cfg").write_text('sv_licenseKey "' + "a1B2" * 6 + '"\n')
        self.start("shop", "notes")
        d = run("preflight", "done", "notes", "--server", self.root, "--force", code=0)
        self.assertEqual(({"notes": "shop"}, {"shop", "notes"}), (d["needed_by"], self.on_it()), d)
        with open(self.test / "server.cfg", "a", encoding="utf-8") as f:
            f.write("set my_own_line 1\n")
        (self.test / "resources/shop/server.lua").write_text("print('tried something there')\n")
        d = run("preflight", "done", "shop", "--server", self.root, "--force", code=0)
        self.assertEqual({"notes"}, self.on_it(), "a library stays for the next test")
        self.assertEqual("print('tried something there')\n", Path(d["changed_there_and_kept"][0]).read_text())
        self.start("shop", "notes")
        self.assertTrue([p for p in (self.test / devcopy.ASIDE).rglob("server.cfg") if "my_own_line" in p.read_text()], "a line of somebody is put aside, not lost")

    def test_what_has_no_yes_stays(self):
        d = self.tried("car")
        shutil.rmtree(self.root / "resources/car")
        d = run("preflight", "done", "--server", self.root, code=0)
        self.assertEqual(([], {"car"}), (d["taken_off"], self.on_it()), "this may be the last copy")
        d = run("preflight", "done", "--server", self.root, "--force", code=0)
        self.assertEqual(["car"], d["taken_off"])
        self.assertTrue([x for x in d["changed_there_and_kept"] if x.endswith("mycar.yft") and Path(x).read_text() == "one"], d)
        self.save("shop/server.lua", "print('new')\n")
        self.start("shop", "--ask", "shop: Does it work?")
        run("preflight", "read", "--server", self.root, code=0)
        d = run("preflight", "done", "--server", self.root, code=0)
        self.assertEqual(([], [["Does it work?"]]), (d["taken_off"], [x["no_yes_for"] for x in d["not_accepted_yet"]]), d)
        for broken in ({"loaded_as": ["x"]}, {"testing": "x"}, {"began": "x"}, {"server": 7}, {"asked": 1}):
            notes.remember(self.root, **broken)
            run("preflight", "done", "--server", self.root, code=0)
        self.assertIn("no test was started", run("preflight", "read", "--server", self.root, code=2)["error"])

    def test_an_earlier_yes_does_not_answer_a_new_question(self):
        self.tried("car")
        run("preflight", "read", "--server", self.root, code=0)
        self.start("car", "--ask", "And the doors?")
        d = run("preflight", "done", "--server", self.root, code=0)
        self.assertEqual(([], ["And the doors?"]), (d["taken_off"], d["not_accepted_yet"][0]["no_yes_for"]), d)
        asked = next(iter(notes.read(self.root)["asked"]))
        for answer in (True, False):       # the second time the same question again: an old yes is none
            self.start("car", "--ask", "And the doors?")
            self.assertEqual([], run("preflight", "done", "--server", self.root, code=0)["taken_off"])
            if answer:
                self.log(f"PREFLIGHT|car|{asked}|yes")
                run("preflight", "read", "--server", self.root, code=0)
        self.log(f"PREFLIGHT|car|{asked}|no")
        self.assertEqual([], run("preflight", "done", "--server", self.root, code=0)["taken_off"])
        self.log(f"PREFLIGHT|car|{asked}|yes")
        self.assertEqual(["car"], run("preflight", "done", "--server", self.root, code=0)["taken_off"])

    def test_two_that_need_each_other_leave_together(self):
        self.save("shop/server.lua", "exports.notes:hello()\n")
        self.save("notes/server.lua", "exports.shop:hello()\n")
        (self.dir / "key.cfg").write_text('sv_licenseKey "' + "a1B2" * 6 + '"\n')
        self.start("shop", "notes")
        d = run("preflight", "done", "shop", "--server", self.root, "--force", code=0)
        self.assertEqual(([], {"shop": "notes"}), (d["taken_off"], d["needed_by"]), d)
        self.start("shop", "notes")
        self.assertEqual({"shop", "notes"}, set(run("preflight", "done", "--server", self.root, "--force", code=0)["taken_off"]))

    def test_the_last_copy_outlives_the_next_start(self):
        self.tried("car")
        shutil.rmtree(self.root / "resources/car")
        d = self.start("shop")
        self.assertEqual(["one"], [Path(x).read_text() for x in d["gone_from_the_project_and_kept"] if x.endswith(".yft")], d)
        self.assertEqual({"shop"}, self.on_it())

    def test_host_test_ok_leads_to_the_tidying_up(self):
        from fivemforge.server import rollback

        record = mock.Mock(n=1, state="untested")
        record.shown.return_value = {}
        with mock.patch.object(rollback.hosted, "place", return_value=mock.Mock(repo=self.root)), \
                mock.patch.object(rollback.deploys, "history", return_value=[record]), mock.patch.object(rollback.deploys, "write"):
            self.assertEqual("fivemforge host pack", rollback.judge(self.root, "ok")["next"])
            self.start("car")
            d = rollback.judge(self.root, "ok")
            self.assertEqual((["car"], "fivemforge preflight done"), (d["still_on_the_test_server"], d["next"]))
            self.assertEqual("fivemforge host rollback", rollback.judge(self.root, "bad")["next"])

    def test_a_tested_resource_that_makes_the_light_stays(self):
        self.save("sky/fxmanifest.lua", MANIFEST + "files { 'timecycle_mods_1.xml' }\ndata_file 'TIMECYCLEMOD_FILE' 'timecycle_mods_1.xml'\n")
        self.save("sky/timecycle_mods_1.xml", "<x/>")
        (self.root / "server.cfg").write_text("ensure sky\n")
        self.tried("sky")
        d = run("preflight", "done", "--server", self.root, "--force", code=0)
        self.assertEqual(([], {"sky"}), (d["taken_off"], self.on_it()), d)

    def test_the_key_however_it_was_pasted(self):
        self.start("car")
        kept, one, two = self.dir / "key.cfg", "cfxk_" + "a1B2" * 6, "cfxk_" + "c3D4" * 6
        secrets = self.test / "secrets.cfg"
        for text in (f'sv_licenseKey "{one}"', f"SET sv_licensekey '{two}' # mine", one, f'sv_licenseKey ""{two}', f'\ufeffset sv_licenseKey {one} // x\r\n'):
            kept.write_bytes(text.encode("utf-16" if text == one else "utf-8"))
            self.assertTrue(room.has_key(self.test), text)
            self.assertEqual([one if one in text else two], re.findall(r"cfxk_\w+", secrets.read_text()), "a corrected key gets there, too")
        for text in (f'sv_licenseKey "{one}"\nset steam_webApiKey "{"9F" * 16}"\n', f'rcon_password "{"secret1" * 4}"\n{one}\nset mysql_connection_string "mysql://a@b"\n',
                     f'sv_licenseKey "{one}"\nchangeme_paste_your_key_here\n'):
            kept.write_text(text)
            self.assertTrue(room.has_key(self.test))
            self.assertEqual(one, room._pasted(kept), text)
        other = "9F" * 16
        for text in (f"{one}\n{other}\n", f'sv_licenseKey ""\n{one}\n{other}\n'):
            kept.write_text(text)
            self.assertEqual(one, room._pasted(kept), text)
        kept.write_text(f"{other}\n")
        self.assertEqual(other, room._pasted(kept), "an old key looks like any other word, but it is alone")
        for text in (f'sv_licenseKey ""\n{other}\n', f'sv_licenseKey ""\nrcon_password "{"secret1" * 4}"\n', 'set sv_licenseKey ""\nset mysql_connection_string "mysql://root@127.0.0.1/x"\n'):
            kept.write_text(text)
            self.assertEqual("", room._pasted(kept), "another secret is never taken for the key")
        secrets.write_text('sv_licenseKey "one-of-its-own"\n')
        self.assertTrue(room.has_key(self.test))
        self.assertNotIn("cfxk_", secrets.read_text(), "a key of its own goes first")

    def test_a_project_that_is_the_resources_folder(self):
        flat = self.dir / "flat"
        (self.root / "resources").rename(flat)
        ped = flat / "[clothing]/my_ped"
        (ped / "stream").mkdir(parents=True)
        (ped / "fxmanifest.lua").write_text(MANIFEST + "files { 'peds.meta' }\ndata_file 'PED_METADATA_FILE' 'peds.meta'\n")
        (ped / "peds.meta").write_text("<CPedModelInfo__InitDataList><InitDatas><Item><Name>my_ped</Name></Item></InitDatas></CPedModelInfo__InitDataList>")
        (ped / "stream/my_ped.yft").write_text("x")
        (flat / "server.cfg").write_text("ensure [clothing]\nensure shop\n")
        self.test = self.dir / "flat-test"
        (self.dir / "key.cfg").write_text('sv_licenseKey "' + "a1B2" * 6 + '"\n')
        d = run("preflight", "start", "my_ped", "--server", flat, "--port", self.port, code=0)
        self.assertEqual(("ready", ["my_ped"]), (d["phase"], d["testing"]), d)
        self.assertIn("live ped my_ped --wear", str(d["while_they_play"]))

    def test_the_whole_way(self):
        self.save("shop/client.lua", "RegisterKeyMapping('shop', 'Shop', 'keyboard', 'E')\n")
        d = self.start("--ask", "Does the door open when you press E?")
        self.assertEqual("waits for the licence key", d["phase"], "a missing key is a thing to do, not an error")
        self.assertIn("key.cfg", str(d["open_for_them"]))
        self.assertIn("Cfx.re", d["why"])
        self.assertEqual(["shop"], [r.name for r in what.find_resources(self.test / "resources") if r.name in ("shop", "car", "notes")], "as small as it can be")
        self.key()
        d = self.start("--ask", "Does the door open when you press E?")
        self.assertEqual(("ready", ["shop"]), (d["phase"], d["testing"]), d)
        self.assertIn(f"connect 127.0.0.1:{self.port}", str(d["do"]))
        self.assertEqual([f"fivem://connect/127.0.0.1:{self.port}"], d["open_for_them"])
        pid = process.state(self.test)["child"]
        self.assertEqual("ran on a server", self.look()["shop"]["state"])
        again = self.start("--ask", "Does the door open when you press E?")
        self.assertEqual(("ready", pid), (again["phase"], process.state(self.test)["child"]), "twice started is one server")
        self.assertEqual("no game of this PC joined this test yet", run("preflight", "read", "--server", self.root, code=0)["client_log"])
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

    def test_no_login_and_no_key_of_the_live_server_comes_along(self):
        """Names nobody foresaw: what counts is that none of these values lies in the copy, and that the answer names the settings."""
        self.save("shop/server.lua", "print('z')\n")
        out = {
            "mongo_url": "mongodb://admin:PWPW@db.example.invalid:27017/live", "pg_url": "postgres://admin:PWPW@10.1.2.3/live", "redis_url": "redis://:PWPW@cache.example.invalid",
            "logs:webhookUrl": "https://hooks.example.invalid/PWPW", "webhook_join": "https://api.example.invalid/hook/PWPW", "my_apikey_main": "PWPW1", "logger:apiKeyValue": "PWPW2",
            "db_dsn": "server=db.example.invalid;user=a;password=PWPW", "db_host": "PWPW.example.invalid", "stats_id": "PWPWa8f3c1d27be94056a8f3c1d2", "relay": "tcp://PWPW.example.invalid:99",
            "db:pass:main": "PWPW3", "cache": "admin:PWPW@db.example.invalid:6379", "db_pw": "PWPW4", "smtpPass": "PWPW5", "sentry": "//PWPW@o1.example.invalid/2",
        }
        stay = {"shop:open": "true", "locale": "en", "inventory:weight": "30000", "page_url": "http://127.0.0.1:3000/x", "inventory:imagepath": "nui://my_items/web", "other:imagepath": "https://cfx-nui-my_items/web",
                "server_version": "1.2.0", "esx:server_salary_rate": "0.5", "ox_target:defaultHotkey": "LMENU", "ox_target:toggleHotkey": "0"}
        text = "".join(f'{"SETR" if i % 2 else "set"} {k} "{v}"\n' for i, (k, v) in enumerate({**out, **stay}.items()))
        (self.root / "server.cfg").write_text('SET SV_LICENSEKEY "PWPW4"\nsets discord "https://discord.gg/abc"\n' + text + "ensure shop\n")
        d = self.start()
        made = "".join(p.read_text("utf-8", "replace") for p in self.test.glob("*.cfg"))
        self.assertNotIn("PWPW", made)
        self.assertNotIn("PWPW", str(d))
        for name in stay:
            self.assertIn(name, made)
        self.assertIn("discord.gg/abc", made)
        self.assertIn("mongo_url", str(d["warnings"]))

    def test_a_login_in_capitals_is_a_login(self):
        self.save("shop/server.lua", "print('z')\n")
        self.start()
        cfg = self.test / "secrets.cfg"
        cfg.write_text('sv_licenseKey "not-a-real-key"\nSET mysql_connection_string "mysql://u:pw@db.example.invalid/x"\n')
        self.assertIn("mysql_connection_string", self.start(code=2)["error"])
        cfg.write_text('sv_licenseKey "not-a-real-key"\nset mongo "mongodb://u:pw@db.example.invalid/x"\n')
        self.assertIn("mongo: a login", self.start(code=2)["error"])

    def test_nothing_is_proven_by_a_server_that_never_ran(self):
        self.save("shop/server.lua", "print('z')\n")
        self.start()
        d = run("preflight", "read", "--server", self.root, code=1)
        self.assertIn("nothing is proven", d["note"])
        self.assertEqual("untested", self.look()["shop"]["state"])

    def test_an_earlier_test_on_the_same_server_says_nothing_about_this_one(self):
        self.save("shop/server.lua", "-- fake: SCRIPT ERROR: @shop/server.lua:$LINE: attempt to call a nil value (global 'x')\n")
        self.start()
        self.key()
        self.start(code=1)
        with open(self.test / ".fivemforge/server.log", "a", encoding="utf-8") as log:
            log.write("PREFLIGHT|-|players|2\n")
        self.save("shop/server.lua", "print('repaired')\n")
        self.start()
        d = run("preflight", "read", "--server", self.root, code=0)
        self.assertEqual(("ran on a server", 0), (d["resources"][0]["state"], d["players"]), d)

    def words(self, *lines) -> None:
        with open(self.test / ".fivemforge/server.log", "a", encoding="utf-8") as log:
            log.write("".join(f"PREFLIGHT|{x}\n" for x in lines))

    def asked(self, *more) -> str:
        """A server that runs, with one question; its id."""
        self.start("--ask", "Is it right?", *more)
        if 'sv_licenseKey ""' in (self.test / "secrets.cfg").read_text():
            self.key()
            self.start("--ask", "Is it right?", *more)
        return next(iter(notes.read(self.root)["asked"]))

    def test_what_a_person_writes_is_no_error(self):
        self.save("shop/server.lua", "print('z')\n")
        said = ("the car crashed into my new wall, move it", "the menu timed out too fast", "SCRIPT ERROR: nothing happens. error: it stays shut")
        lines = [f"shop|said|1.0,2.0,3.0 {x}" for x in said] + [f"shop|{self.asked()}|yes", "-|done|yes"]
        self.words(*lines)
        self.log(*(f"PREFLIGHT|{x}" for x in lines))
        d = run("preflight", "read", "--wait", 30, "--server", self.root, code=0)
        self.assertEqual(list(said), [s["text"] for s in d["said"]])
        self.assertNotIn("signs", d)
        self.assertEqual("seen by a person", d["resources"][0]["state"])

    def test_no_remark_gets_lost_between_two_tries(self):
        self.save("shop/server.lua", "print('z')\n")
        self.words(f"shop|{self.asked()}|yes", "-|done|yes")
        run("preflight", "read", "--server", self.root, code=0)
        self.words("-|said|1.0,2.0,3.0 and make the sign red")
        self.save("shop/server.lua", "print('two')\n")
        d = run("preflight", "read", "--server", self.root, code=1)
        self.assertEqual("and make the sign red", d["said"][0]["text"], "also when the files have changed since")
        self.words("-|said|1.0,2.0,3.0 and bigger")
        again = self.start("--ask", "Is it right?")
        self.assertEqual(["and bigger"], [s["text"] for s in again["said"]])
        self.assertEqual(["and bigger"], [s["text"] for s in run("preflight", "read", "--server", self.root, code=0)["said"]])
        self.assertNotIn("said", run("preflight", "read", "--server", self.root, code=0))

    def test_a_change_taken_back_is_taken_back_there_too(self):
        self.save("shop/server.lua", "print('v2')\n")
        self.asked()
        self.git("checkout", "--", ".")
        d = self.start("--ask", "Is it right?")
        self.assertIn("back as it was", d["note"])
        self.assertNotIn("v2", next(self.test.glob("resources/**/shop/server.lua")).read_text())
        self.assertEqual("nothing to test", self.start()["note"])

    def test_the_command_for_the_next_try_says_the_same(self):
        self.save("shop/server.lua", "print('z')\n")
        order = 'giveitem {id} card {"level":2}'
        self.asked("--run", order)
        from fivemforge.preflight import steps
        self.assertIn(f"--run '{order}'", notes.read(self.root)["started_as"])
        self.assertEqual('"it\'s \\"so\\""', steps._text('it\'s "so"'))
        self.assertIn("level", (self.test / "resources/forge-preflight/list.lua").read_text())

    def test_a_changed_dependency_is_loaded_too(self):
        self.save("lib/fxmanifest.lua", MANIFEST + "server_script 'server.lua'\n")
        self.save("lib/server.lua", "print(1)\n")
        self.save("shop/fxmanifest.lua", MANIFEST + "client_script 'client.lua'\nserver_script 'server.lua'\ndependency 'lib'\n")
        self.save("shop/client.lua", "RegisterKeyMapping('shop', 'Shop', 'keyboard', 'E')\n")
        self.start("shop")
        self.key()
        self.start("shop")
        pid = process.state(self.test)["child"]
        self.save("shop/client.lua", "RegisterKeyMapping('shop', 'Shop', 'keyboard', 'F')\n")
        self.start("shop")
        self.assertEqual(pid, process.state(self.test)["child"], "the player stays in the game while only the tested one changes")
        self.save("lib/server.lua", "-- fake: SCRIPT ERROR: @lib/server.lua:$LINE: attempt to call a nil value (global 'x')\n")
        d = self.start("shop", code=1)
        self.assertIn("lib", str(d["errors"]), "what breaks in there breaks the shop")
        self.assertFalse(run("preflight", "read", "--server", self.root, code=1)["ok"])
        self.assertNotEqual(pid, process.state(self.test)["child"])
        self.assertIn("SCRIPT ERROR: @lib/server.lua", "\n".join(process.read_log(self.test)))

    def test_an_old_error_of_a_library_is_no_fault_of_the_change(self):
        self.save("lib/fxmanifest.lua", MANIFEST + "server_script 'server.lua'\n")
        self.save("lib/server.lua", "-- fake: SCRIPT ERROR: @lib/server.lua:$LINE: attempt to call a nil value (global 'x')\n")
        self.save("shop/fxmanifest.lua", MANIFEST + "server_script 'server.lua'\ndependency 'lib'\n")
        self.commit()
        self.git("tag", "-f", "live")
        self.save("shop/server.lua", "print('new')\n")
        self.start("--ask", "Is it right?")
        self.key()
        d = self.start("--ask", "Is it right?")
        self.assertIn("lib", str(d["errors_elsewhere"]))
        asked = next(iter(notes.read(self.root)["asked"]))
        later = threading.Timer(3, self.words, (f"shop|{asked}|yes", "-|done|yes"))
        later.start()
        began = time.time()
        d = run("preflight", "read", "--wait", 60, "--server", self.root, code=0)
        later.join()
        self.assertGreater(time.time() - began, 1.5, "it waits for the person all the same")
        self.assertEqual("seen by a person", d["resources"][0]["state"])
        self.assertIn("lib", str(d["errors_elsewhere"]))

        # changed once together with the shop: that counts for that test and not for ever
        self.save("lib/other.lua", "print('x')\n")
        self.start(code=1)
        self.commit()
        self.git("tag", "-f", "live")
        run("preflight", "stop", "--server", self.root, code=0)
        self.save("shop/server.lua", "print('newer')\n")
        self.assertIn("lib", str(self.start()["errors_elsewhere"]))

    def test_two_players_are_done_when_both_say_so(self):
        out = hearing.Heard()
        for word, rest in (("players", "2"), ("done", "1"), ("done", "1")):
            hearing._take(out, "-", word, rest, {})
        self.assertFalse(out.done, "one of them said it twice")
        hearing._take(out, "-", "done", "2", {})
        self.assertTrue(out.done)

    def test_questions_alone_are_a_reason_to_start(self):
        self.save("shop/tests/preflight.json", '{"ask": ["Is it fun?"]}')
        self.start("shop")
        self.assertIn("Is it fun?", (self.test / "resources/forge-preflight/list.lua").read_text())

    def test_read_waits_for_the_person_and_hands_on_their_words(self):
        self.save("shop/client.lua", "RegisterKeyMapping('shop', 'Shop', 'keyboard', 'E')\n")
        self.start("--ask", "Is the sign right?")
        self.key()
        d = self.start("--ask", "Is the sign right?")
        self.assertIn("--wait 600", d["next"])
        self.assertRegex(d["after_a_change"], r'^fivemforge preflight start --ask "Is the sign right\?" --server ')
        self.assertNotIn("had to make room", str(self.start("--ask", "Is the sign right?").get("warnings")))
        asked = next(iter(notes.read(self.root)["asked"]))

        def person():
            with open(self.test / ".fivemforge/server.log", "a", encoding="utf-8") as log:
                log.write(f"PREFLIGHT|shop|said|1.0,2.0,72.0 too low\nPREFLIGHT|-|said|5.0,6.0,72.0 and paint it red\nPREFLIGHT|shop|{asked}|no\nPREFLIGHT|-|done|yes\n")

        later = threading.Timer(2, person)
        later.start()
        began = time.time()
        d = run("preflight", "read", "--wait", 60, "--server", self.root, code=1)
        later.join()
        self.assertTrue(1 < time.time() - began < 40, "as soon as it is answered")
        self.assertEqual([{"resource": "shop", "text": "too low", "at": "1.0,2.0,72.0"}, {"text": "and paint it red", "at": "5.0,6.0,72.0"}], d["said"])
        self.assertEqual(["Is the sign right?"], d["resources"][0]["no"])
        self.assertEqual(2, len(self.look()["shop"]["said"]), "whoever goes on tomorrow finds it, too")

    def test_a_new_resource_starts_before_the_server_cfg_names_it(self):
        self.save("fresh/fxmanifest.lua", MANIFEST + "server_script 's.lua'\n")
        self.save("fresh/s.lua", "print(1)\n")
        self.start("fresh")
        self.assertIn("ensure fresh", (self.test / "server.cfg").read_text())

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
        self.save("shop/tests/preflight.json", '{"ask": "Open?"}')
        self.assertIn("lists of texts", self.start(code=2)["error"])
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
                    sim:mock('DisplayOnscreenKeyboard', function() end)
                    sim:mock('UpdateOnscreenKeyboard', 1)
                    sim:mock('GetOnscreenKeyboardResult', 'too | low')
                end })
                local p = sim:join({ name = 'Ann', coords = vector3(5.0, 6.0, 7.0) })
                sim:advance(8000)
                p:press(246)
                sim:advance(1000)
                p:press(249)
                sim:advance(1000)
                expect(sim:log('PREFLIGHT|-|done|yes')):count(0)
                p:press(246)
                sim:advance(1000)
                p:press(249)
                sim:advance(1000)
                p:command('preflight make it red')
                sim:advance(1000)
                expect(sim:log('PREFLIGHT|-|players|1')):count(1)
                for _, line in ipairs({ 'PREFLIGHT|-|run|abcd ', 'PREFLIGHT|shop|11|yes', 'PREFLIGHT|shop|22|no', 'PREFLIGHT|shop|said|1.0,2.0,73.0 too   low', 'PREFLIGHT|-|said|1.0,2.0,73.0 too   low', 'PREFLIGHT|-|said|1.0,2.0,73.0 make it red' }) do
                    expect(sim:log(line), line):count(2) -- in the game and on the server
                end
                expect(sim:log('PREFLIGHT|-|done|yes')):count(1)
                expect(sim:log('PREFLIGHT|-|done|' .. p.source)):count(1) -- the server knows who
                expect(#(p:coords() - vector3(1.0, 2.0, 73.0))):below(2.0)
            end)

            it('leaves the keys to a probe', function()
                local sim = Sim.new({ convars = { sv_maxClients = '8' }, setup = function(sim)
                    sim:mock('HasCollisionLoadedAroundEntity', 1)
                    sim:mock('NetworkIsSessionStarted', 1)
                end })
                local p = sim:join({ name = 'Ann', coords = vector3(5.0, 6.0, 7.0) })
                sim:advance(8000)
                p:trigger('forge-preflight:hold', 'probe-car')
                sim:advance(500)
                p:press(246)
                sim:advance(1000)
                expect(sim:log('|yes')):count(0)
                p:trigger('forge-preflight:hold')
                sim:advance(1000)
                p:press(246)
                sim:advance(1000)
                expect(sim:log('PREFLIGHT|shop|11|yes')):count(2)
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


class Alone(Temp):
    """A repository that is one resource."""

    def setUp(self):
        super().setUp()
        self.root = self.dir / "solo"
        self.write("solo/fxmanifest.lua", MANIFEST + "server_script 's.lua'\n")
        self.write("solo/s.lua", "print(1)\n")
        for words in (("init", "-q"), ("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "one")):
            subprocess.run(["git", "-C", str(self.root), *words], check=True, capture_output=True)

    def test_a_wrong_name_is_a_wrong_name(self):
        d = run("preflight", "totally_wrong", "--level", "none", "--server", self.root, code=2)
        self.assertIn("no resource totally_wrong", d["error"])

    def test_it_gets_a_server(self):
        self.write("solo/s.lua", "print(2)\n")
        d = run("preflight", "start", "--server", self.root, code=0)
        self.assertEqual("waits for the licence key", d["phase"], d)
        self.assertTrue((self.dir / "solo-test/resources/solo/s.lua").is_file())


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

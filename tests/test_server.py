"""server, db and profile: server.cfg reading and rules, creation, advisories, processes, schemas, recordings."""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from support import FIXTURES, ROOT, Temp, needs, ready, run

from fivemforge import frameworks, lint
from fivemforge.server import advisories, artifacts, cfg, create, database, logs, process
from fivemforge.util import ForgeError

FAKE = FIXTURES / "live" / "fake_server.py"
SAFE = 'endpoint_add_tcp "127.0.0.1:30120"\nendpoint_add_udp "127.0.0.1:30120"\nsv_maxClients 8\nsv_master1 ""\n'


def free_port() -> int:
    """Free for tcp and udp: Windows can hold a block of one kind that is free for the other."""
    while True:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if not process._busy({kind: [("127.0.0.1", port)] for kind in ("tcp", "udp")}):
            return port


class ServerCfg(Temp):
    def rules(self, text: str, edition: str = "legacy", secrets: str | None = None) -> dict:
        self.write("server.cfg", text)
        if secrets is not None:
            self.write("secrets.cfg", secrets)
        out = {}
        for f in cfg.check(self.dir, edition, []):
            out.setdefault(f["rule"], []).append(f["line"])
        return out

    def test_reads_like_the_server(self):
        self.write("server.cfg", 'set a "x; y" # note; ensure hidden\nsetr list ["a",\n  "b"]\nexec more.cfg\nset b 2\n// old\n')
        self.write("more.cfg", "SET B 1\nensure one\n")
        c = cfg.parse(self.dir)
        self.assertEqual("x; y", c.value("a"))
        self.assertEqual("2", c.value("B"), "names ignore case and the last value wins")
        self.assertEqual(["hidden", "one"], [x.args[0] for x in c.commands("ensure")], "a semicolon ends a comment")
        self.assertEqual(["server.cfg", "more.cfg"], c.files)
        self.assertEqual(["hidden"], [x.args[0] for x in c.leaks])
        self.assertEqual(json.loads('["a", "b"]'), json.loads(c.value("list")))

    def test_findings(self):
        self.assertEqual({}, self.rules(SAFE + "exec secrets.cfg\n", secrets='sv_licenseKey ""\n'))
        got = self.rules(
            SAFE + 'sv_licenseKey "cfxk_abc_def"\nenusre shop\nset onesync_enabled 1\nsv_enforceGameBuild 1234\nensure shop\nsetr shop:tax 1\n'
        )
        self.assertIn("CFG-SECRET", got)
        self.assertEqual([6], got["CFG-UNKNOWN"])
        self.assertEqual([8], got["CFG-BUILD"])
        self.assertIn("CFG-RESOURCE", got)

    def test_a_locked_convar_needs_a_line_per_reader(self):
        self.write(
            "server.cfg",
            SAFE + "add_convar_permission db read secret_text\nadd_convar_permission db write secret_text\nensure db\nensure other\nensure third\n",
        )
        self.resource("resources/db", {"server.lua": "local x = GetConvar('secret_text', '')\n"})
        self.resource("resources/other", {"server.lua": "local x = GetConvar('secret_text', '')\n"})
        self.resource("resources/third", {"server.lua": "print(1)\n"})
        got = [(f["line"], f["fix"]) for f in cfg.check(self.dir, "legacy") if f["rule"] == "CFG-GRANT"]
        self.assertEqual(
            [(6, "add_convar_permission oxmysql read mysql_connection_string"), (8, "add_convar_permission other read secret_text")], got
        )

    def test_a_resource_with_every_command_is_named_with_what_it_runs(self):
        lines = "add_ace resource.qb-core command allow\nadd_ace resource.tool command allow\nadd_ace resource.tool command.stop allow\nensure tool\n"
        self.write("server.cfg", SAFE + lines)
        self.resource("resources/tool", {"server.lua": "ExecuteCommand('refresh')\nExecuteCommand(('ensure %s'):format(GetCurrentResourceName()))\n"})
        got = [f for f in cfg.check(self.dir, "legacy") if f["rule"] == "CFG-OPEN"]
        self.assertEqual([(6, "warning")], [(f["line"], f["level"]) for f in got], "the line of the QBCore recipe stays")
        self.assertIn("its scripts run ensure, refresh", got[0]["message"])
        self.assertIn("add_ace resource.tool command.ensure allow; add_ace resource.tool command.refresh allow", got[0]["fix"])

    def test_messages_never_show_a_secret(self):
        self.write(
            "server.cfg",
            SAFE + 'sv_licenseKey "cfxk_abcdef_ghijkl"\nset mysql_connection_string "mysql://root:hunter2@db.example/x"\nrcon_password hunter3\n',
        )
        text = json.dumps(cfg.check(self.dir, "legacy", []))
        for secret in ("ghijkl", "hunter2", "hunter3"):
            self.assertNotIn(secret, text)

    def test_check_runs_the_rules_on_a_server_folder(self):
        self.write("server.cfg", SAFE + "ensure shop\nsv_maxClients 5000\n")
        self.resource("resources/shop", {"server.lua": "print('hi')\n"})
        d = run("check", self.dir)
        self.assertTrue(any(f["rule"].startswith("CFG-") and "server.cfg" in f["at"] for f in d["findings"]), d)
        alone = run("check", self.dir / "resources" / "shop")
        self.assertFalse([f for f in alone["findings"] if f["rule"].startswith("CFG-")])

    def test_third_party_findings_are_counted_not_listed(self):
        self.write("server.cfg", SAFE + "ensure [theirs]\n")
        self.write(".fivemforge.json", '{"server": {"third_party": ["[theirs]"]}}')
        bad = "local x = = 1\nexports.shop.buy(1)\n"
        self.resource("resources/[theirs]/broken", {"server.lua": bad})
        self.resource("resources/[theirs]/sloppy", {"server.lua": "exports.shop.buy(1)\n"})
        self.resource("resources/mine", {"server.lua": "exports.shop.buy(1)\n"})
        d = run("check", self.dir)
        self.assertEqual({"mine", "broken"}, {f["at"].split("/")[0] for f in d["findings"] if f["rule"] in ("SYNTAX", "EXPORT-DOT")}, d)
        self.assertEqual(["sloppy"], d["third_party"]["errors_in"], "broken is listed: its file does not even load")
        self.assertIn(" --level error` shows it", d["third_party"]["note"])
        self.assertTrue(run("check", self.dir / "resources/[theirs]/sloppy")["findings"], "checked by itself it shows")

    def test_what_breaks_my_caller_is_shown_at_the_caller(self):
        """An export of other people's code that loses its second value: hidden in their folder, listed where mine reads it."""
        self.write("server.cfg", SAFE + "ensure [theirs]\nensure mine\n")
        self.write(".fivemforge.json", '{"server": {"third_party": ["[theirs]"]}}')
        self.resource("resources/[theirs]/rows", {"server.lua": "exports('make', function(n) if n then return nil, 'taken' end return 1 end)\n"})
        self.resource("resources/mine", {"server.lua": "local id, why = exports.rows:make(1)\nprint(id, why)\n"})
        d = run("check", self.dir)
        self.assertIn(("EXPORT-NIL", "mine/server.lua:1", "warning"), {(f["rule"], f["at"], f["level"]) for f in d["findings"]})

    def test_pools_differ_between_the_editions(self):
        text = SAFE + 'increase_pool_size "MaxVehicleModelInfos" 1000\nincrease_pool_size "TxdStore" 50001\n'
        self.assertEqual([5, 6], self.rules(text)["CFG-POOL"])
        self.assertEqual([6], self.rules(text, "enhanced")["CFG-POOL"])
        d = run("server", "setting", "increase_pool_size", "--edition", "enhanced", code=0)
        self.assertEqual(1000, d["settings"]["increase_pool_size"]["largest_increase"]["MaxVehicleModelInfos"])
        self.assertEqual(50, run("server", "setting", "ratelimiter_netevent_rate", code=0)["settings"]["rateLimiter_netEvent_rate"]["default"])
        rcon = run("server", "setting", "rateLimiter_rcon_rate", code=0)["settings"]["rateLimiter_rcon_rate"]
        self.assertEqual((0.2, True), (rcon["default"], "Enhanced" in rcon["note"]))  # the one limit that differs between the platforms

    def test_setting(self):
        self.assertIn("sv_entityLockdown", run("server", "setting", "SV_ENTITYLOCKDOWN", code=0)["settings"])
        d = run("server", "setting", "sv_entitylockdwn", code=1)
        self.assertIn("sv_entityLockdown", d["settings"]["sv_entitylockdwn"]["close"])


class Create(Temp):
    def test_refuses_bad_targets(self):
        self.write("full/x.txt", "x")
        self.assertIn("not empty", run("server", "create", self.dir / "full", code=2)["error"])
        self.assertIn("name one new folder", run("server", "create", code=2)["error"])
        run("server", "create", self.dir / "a", "--port", "80", code=2)
        run("server", "create", self.dir / "a", "--framework", "vrp", code=2)
        self.assertFalse((self.dir / "a").exists())

    def test_says_how_to_get_a_missing_framework(self):
        with mock.patch.object(frameworks, "probe", return_value={"ready": False}):
            d = run("server", "create", self.dir / "a", "--framework", "esx", code=2)
        self.assertEqual("fivemforge setup libs esx", d["next"])
        self.assertFalse((self.dir / "a").exists())

    def test_every_variant_passes_check(self):
        for name in create.LAYOUT:
            sets = ["libs"] + ([name] if name not in ("none", "own") else [])
            if not all(frameworks.probe(s)["ready"] for s in sets):
                continue
            with self.subTest(name):
                folder = self.dir / f"my {name}"
                d = run("server", "create", folder, "--framework", name, "--edition", "enhanced" if name == "ox" else "legacy", code=0)
                checked = run("check", folder, "--edition", d["edition"])
                self.assertEqual((0, 0), (checked["errors"], checked["warnings"]), checked["findings"])
                parsed = cfg.parse(folder)
                self.assertEqual("empty", cfg.licence(parsed)["state"])
                self.assertFalse(cfg.is_public(parsed))
                self.assertEqual([], parsed.leaks)
                started = [x.args[0] for x in parsed.commands("ensure")]
                self.assertEqual(create.START[name] + ["[local]"], started)
                for s in started:
                    self.assertTrue(any((folder / "resources").rglob(s.replace("[", "[[]"))), s)
                self.assertIn("secrets.cfg", (folder / ".gitignore").read_text())
                if os.name != "nt":
                    self.assertEqual(0, (folder / "secrets.cfg").stat().st_mode & 0o077, "a password only its owner may read")
                self.assertEqual(
                    name != "none", "add_convar_permission oxmysql read mysql_connection_string" in (folder / "permissions.cfg").read_text()
                )
                for sql in d.get("sql", []):
                    self.assertNotRegex((folder / sql).read_text(encoding="utf-8"), r"(?im)^\s*(create database|use )")

    @needs("sim", "libs", "qbcore")
    def test_qbcore_logs_players_in(self):
        folder = self.dir / "s"
        run("server", "create", folder, "--framework", "qbcore", code=0)
        self.write(
            "s/resources/[local]/probe/tests/login_spec.lua",
            """
            it('gives each player one character and finds it again', function()
              local sim = Sim.new { players = 2 }
              sim:advance(15000)
              local ids = sim:eval('qb-devlogin', [[
                local t = {}
                for _, id in ipairs(GetPlayers()) do t[#t + 1] = exports['qb-core']:GetPlayer(tonumber(id)).PlayerData.citizenid end
                return t
              ]])
              expect(#ids):is(2)
              expect(ids[1] ~= ids[2]):is(true)
              expect(#sim:errors()):is(0)
            end)""",
        )
        self.write("s/resources/[local]/probe/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nversion '1.0.0'\ndependency 'qb-devlogin'\n")
        d = run("test", folder / "resources/[local]/probe", "--framework", "qbcore")
        self.assertTrue(d["ok"], d)

    @needs("sim", "libs")
    def test_a_server_on_a_core_of_its_own(self):
        folder = self.dir / "city"
        run("server", "create", folder, "--framework", "own", code=0)
        got = run("boot", folder, "--login", "--players", 2, "--seconds", 5, code=0)
        self.assertEqual({"joined": 2, "with_a_character": 2}, got["players"])

        def bridge():
            return [(f["level"], f["message"]) for f in run("check", folder, "--rule", "CFG-BRIDGE")["findings"]]

        self.assertEqual([], bridge())
        copy, config = folder / "resources/[ox]/ox_inventory/modules/bridge/core", folder / "server.cfg"
        mine = folder / "resources/[core]/core/ox_inventory/client.lua"
        mine.write_text(mine.read_text(encoding="utf-8") + "-- new\n", encoding="utf-8")
        self.assertEqual("warning", bridge()[0][0])
        shutil.rmtree(copy)  # what an update of ox_inventory does
        self.assertEqual([("error", "ox_inventory has no folder modules/bridge/core")], bridge())
        self.assertEqual({"core": "resources/[ox]/ox_inventory/modules/bridge/core"}, run("server", "add", folder, "ox_inventory", code=0)["bridge"])
        self.assertIn("-- new", (copy / "client.lua").read_text(encoding="utf-8"))
        self.assertEqual([], bridge())
        config.write_text(config.read_text(encoding="utf-8").replace('setr inventory:framework "core"\n', ""), encoding="utf-8")
        self.assertIn("works for esx, but the framework of this server is core", bridge()[0][1])
        config.write_text(config.read_text(encoding="utf-8") + 'setr inventory:framework "core"\n', encoding="utf-8")

        # a script for ESX moved to it: its own specs run with this core; two of them count grades from 0
        moved = run("port", FIXTURES / "fw/esx_fishing", "--to", "own", "--out", folder / "resources/[local]", code=1)
        self.assertEqual((0, True, True, 4, 2), (moved["left"], moved["check"]["ok"], moved["boot"]["ok"], moved["test"]["passed"], moved["test"]["failed"]))
        self.assertIn("grades of this core, from 1", moved["test"]["note"])
        spec = folder / "resources/[local]/esx_fishing/tests/fishing_spec.lua"
        spec.write_text(spec.read_text(encoding="utf-8").replace("setJob('police', 1)", "setJob('police', 2)"), encoding="utf-8")
        self.assertEqual(6, run("test", spec.parent.parent, code=0)["passed"])

    @needs("sim", "libs", "qbox")
    def test_a_new_resource_fits_its_server(self):
        """The framework of the server is the default of `new` and `recipe`, and specs that know nothing about it run without it."""
        for framework, resource, has in (("qbox", "qbx_core", "server/framework/qbox.lua"), ("own", "core", "server/framework/own.lua")):
            with self.subTest(framework):
                local = self.dir / framework / "resources/[local]"
                run("server", "create", self.dir / framework, "--framework", framework, code=0)
                made = run("new", "script", "depot", "--in", local, code=0)
                self.assertIn(has, made["files"])
                self.assertIn(f"this server runs {resource}", made["note"])
                self.assertNotIn(has, run("new", "script", "plain", "--in", local, "--set", "framework=standalone", code=0)["files"])
                run("new", "hud", "bars", "--in", local, code=0)
                got = run("test", local, code=0)
                self.assertEqual({"depot", "plain", "bars"}, {Path(k).name for k in got["resources"]})
                if framework == "qbox":
                    self.assertIn("--framework qbox", run("test", local / "bars", code=0)["without_framework"])
        choices = {p.parent.name: json.loads(p.read_text(encoding="utf-8")).get("vars", {}).get("framework", {}).get("choices", ["own"])
                   for p in (ROOT / "src/fivemforge/templates").glob("*/template.json")}
        for template in [name for name, known in sorted(choices.items()) if "own" not in known][:1]:
            self.assertRegex(run("new", template, "other", "--in", local, code=0)["note"], r"no version for it.+Choices: \w")

    @needs("sim", "libs", "ox", "qbox")
    def test_boot_takes_the_framework_of_the_server(self):
        for framework in ("ox", "qbox"):
            with self.subTest(framework):
                folder = self.dir / framework
                run("server", "create", folder, "--framework", framework, code=0)
                self.assertEqual(framework, run("boot", folder, "--seconds", "5", code=0)["framework"])
                (folder / ".fivemforge.json").unlink()  # a server the forge did not make
                self.assertEqual(framework, run("boot", folder, "--seconds", "5", code=0)["framework"])

    @needs("fxserver", "libs")
    def test_scan_finds_nothing_in_a_new_server(self):
        run("server", "create", self.dir / "s", code=0)
        d = run("server", "scan", self.dir / "s", code=0)
        self.assertEqual([], d["findings"]["items"])

    @needs("fxserver")
    def test_scan_names_file_and_line(self):
        self.write("s/server.cfg", SAFE + "ensure shop\n")
        self.write("s/resources/shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nthis is not lua\n")
        d = run("server", "scan", self.dir / "s", code=1)
        self.assertIn("resources/shop/fxmanifest.lua:3", [f["at"] for f in d["findings"]["items"]], d)

    @needs("fxserver")
    def test_scan_names_a_missing_dependency(self):
        """The program ends at the missing licence key, before it looks for dependencies: the scan was silent about them."""
        self.write("s/server.cfg", SAFE + "ensure taxi\n")
        self.write("s/resources/taxi/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\ndependency 'nowhere'\n")
        d = run("server", "scan", self.dir / "s", code=1)
        rows = {f["rule"]: f for f in d["findings"]["items"]}
        self.assertIn("nowhere", rows["CFG-DEPENDENCY"]["message"])
        self.assertRegex(rows["CFG-DEPENDENCY"]["at"], r"^server\.cfg:\d+$")


class Advisories(Temp):
    def test_ranges(self):
        for version, ranges, want in [
            ("3.36.0", ">=3.18.0 <3.37.2", True),
            ("3.37.2", ">=3.18.0 <3.37.2", False),
            ("v1.3.1", "<1.3.2", True),
            ("1.3.2b", "<1.3.2", True),
            ("1.3.2-custom", "<1.3.2", None),
            (None, "<1.3.2", None),
            ("latest", "<2", None),
            ("1.2.9", "~1.2.3", True),
            ("1.3.0", "~1.2.3", False),
            ("0.2.9", "^0.2.3", True),
            ("0.3.0", "^0.2.3", False),
            ("1.5", "1.x", True),
            ("2.0", "*", True),
            (None, "*", True),
            ("1.4", "1.0 - 1.4", True),
            ("1.4.1", "1.0 - 1.4", False),
            ("1.2", "1.0 || 1.2", True),
            ("abc1234", "abc1234def", True),
            ("1.0.0.5", "<1.0.0.6", True),
            ("1.2", ">1.x", False),
        ]:
            self.assertIs(advisories.affected(version, ranges), want, (version, ranges))
        for bad in ("", "<", "=>1", "1,2", "<abc"):
            self.assertRaises(ValueError, advisories.affected, "1", bad)

    def test_rule_and_report(self):
        feed = {
            "fetched": "2026-12-01",
            "advisories": [
                {
                    "resource_name": "shop",
                    "affected_versions": "<2",
                    "summary": "a hole",
                    "severity": "critical",
                    "created_at": "2026-11-01T00:00:00Z",
                }
            ],
        }
        with mock.patch.object(advisories, "load", return_value=feed):
            self.write("server.cfg", SAFE)
            self.resource("resources/shop-main", {"server.lua": "print(1)\n"})
            f = [x for x in run("check", self.dir, code=1)["findings"] if x["rule"] == "ADVISORY"]
            self.assertIn("2026-11-08", f[0]["message"])
            self.assertEqual("affected", run("server", "advisories", self.dir, code=1)["hits"][0]["state"])

    def test_bundled_copy_is_readable(self):
        for a in json.loads(advisories.BUNDLED.read_text(encoding="utf-8"))["advisories"]:
            self.assertIsNone(advisories.affected(None, a["affected_versions"]))


class Logs(Temp):
    def test_all_three_formats(self):
        for line, level, source, text in [
            ("\x1b[92m[    c-scripting-core]\x1b[0m Failed to load script gone.lua.", "error", "c-scripting-core", "Failed to load script gone.lua."),
            ("[12:00:01] [warning] [ net ] slow", "warning", "net", "slow"),
            (
                "[     47078] [b3095_GTAProce]             MainThrd/ ^1SCRIPT ERROR: @shop/client.lua:3: nope^7",
                "error",
                "",
                "SCRIPT ERROR: @shop/client.lua:3: nope",
            ),
            ("\x1b[91mFatal Error: This server does not have a license key", "error", "", "This server does not have a license key"),
        ]:
            got = logs.parse(line)
            self.assertEqual((level, source, text), (got["level"], got["source"], got["text"]))

    def test_repeats_count_once_and_keys_are_masked(self):
        d = logs.problems(["[script:a] SCRIPT ERROR: @a/s.lua:1: x"] * 4 + ["Error: bad key cfxk_abcdef_ghijkl"])
        self.assertEqual([4, 1], [x["count"] for x in d["items"]])
        self.assertNotIn("ghijkl", json.dumps(d))

    def test_which_resource_has_how_many(self):
        d = logs.problems(["[script:a] SCRIPT ERROR: @a/s.lua:1: x"] * 4 + ["[script:b] SCRIPT ERROR: @c/s.lua:1: y", "Couldn't start resource shop.", "Error: something"])
        self.assertEqual({"a": 4, "c": 1, "shop": 1}, d["by_resource"])
        self.assertNotIn("by_resource", logs.problems(["[script:a] SCRIPT ERROR: @a/s.lua:1: x"]))

    def test_a_second_try_that_works(self):
        d = logs.problems(["Couldn't start resource shop.", "Couldn't start resource bank.", "Started resource shop"])
        self.assertEqual(["bank"], [x["resource"] for x in d["verdict"]["not_started"]])
        self.assertTrue(d["items"][0]["started_later"])

    def test_the_last_minutes_and_the_line_of_code(self):
        self.write("server.cfg", "ensure shop\n")
        self.write("resources/shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 's.lua'\n")
        self.write("resources/shop/s.lua", "local a = 1\nlocal b = a.x.y\nlocal c = 2\n")
        def at(ago):
            return time.strftime("%H:%M:%S.000 ", time.localtime(time.time() - ago))
        self.write(".fivemforge/server.log", f"{at(7200)}[script:old] SCRIPT ERROR: @old/s.lua:1: x\n{at(30)}[script:shop] SCRIPT ERROR: @shop/s.lua:2: attempt to index a nil value\n")
        d = run("server", "logs", self.dir, "--since", "10m", code=1)
        self.assertEqual((1, ["1: local a = 1", "2: local b = a.x.y", "3: local c = 2"]), (d["errors"], d["items"][0]["code"]))
        self.assertEqual(2, run("server", "logs", self.dir, "--since", "3h", code=1)["errors"])
        self.assertEqual(0, run("server", "logs", self.dir, "--since", "5s", code=0)["errors"])
        run("server", "logs", self.dir, "--since", "yesterday", code=2)


class EmptyFolder(Temp):
    def test_a_folder_without_a_resource_is_no_error_and_a_missing_one_is(self):
        """What a new server says about its own empty [local]."""
        for name in ("resources/[local]/.gitkeep", "resources/[own]/shop/fxmanifest.lua"):
            p = self.dir / name
            p.parent.mkdir(parents=True)
            p.write_text("fx_version 'cerulean'\ngame 'gta5'\n" if p.suffix else "")
        lines = [f"[ citizen-server-impl] Couldn't find resource category [{n}]." for n in ("local", "own", "gone")]
        with mock.patch.object(process, "read_log", return_value=lines):
            found = process._summary(self.dir, {"phase": "ready"})["problems"]
        self.assertEqual((2, False), (found["errors"], "[local]" in str(found)), found)

    def test_a_new_server_writes_no_line_the_server_refuses(self):
        run("server", "create", self.dir / "new", code=0)
        self.assertNotRegex((self.dir / "new/server.cfg").read_text(encoding="utf-8"), r"(?m)^\s*(set )?onesync")


class Processes(Temp):
    """The whole life of a server, with a stand-in that prints and answers like the real one."""

    def setUp(self):
        super().setUp()
        self.port = free_port()
        for p in (
            mock.patch.object(artifacts, "require", return_value=(1, Path(sys.executable))),
            mock.patch.object(process, "set_config"),
            mock.patch.object(process, "argv_for", return_value=[sys.executable, str(FAKE), "+exec", "server.cfg"]),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(process.stop, self.dir, 0)

    def server(self, mode: str = "ready", key: str = "not-a-real-key") -> None:
        self.write(
            "server.cfg",
            f'endpoint_add_tcp "127.0.0.1:{self.port}"\nendpoint_add_udp "127.0.0.1:{self.port}"\nset fake_mode "{mode}"\nexec secrets.cfg\nensure shop\n',
        )
        self.write("secrets.cfg", f'sv_licenseKey "{key}"\n')

    def test_a_process_is_known_by_its_start(self):
        """Without this nothing can be stopped for certain. macOS has no /proc and answered nothing at all."""
        mine = process.born(os.getpid())
        self.assertTrue(mine)
        self.assertEqual(mine, process.born(os.getpid()))
        # in the group of this test: ending it must not end everything around it, as it once did on Linux
        child = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        try:
            since = process.born(child.pid)
            self.assertTrue(since and since >= mine)
            self.assertFalse(process.kill_tree(child.pid, since - 1), "another program with the same number is left alone")
            self.assertTrue(process.kill_tree(child.pid, since))
            until = time.time() + 10
            while process.born(child.pid) and time.time() < until:
                time.sleep(0.05)
            self.assertIsNone(process.born(child.pid), "ended, and nobody has collected it yet")
        finally:
            child.kill()
            child.communicate()

    def test_start_run_restart_stop(self):
        self.server()
        d = run("server", "start", self.dir, code=0)
        self.assertEqual("ready", d["phase"], d)
        self.assertEqual("0 of 8", d["players"])
        pid = d["pid"]
        self.assertIn("already running", run("server", "start", self.dir, code=0)["note"])
        self.assertIn("Started resource shop", " ".join(run("server", "run", "ensure", "shop", "--server", self.dir, code=0)["output"]))
        d = run("server", "run", "ensure broken", "--server", self.dir, code=1)
        self.assertIn("attempt to index a nil value", d["problems"]["items"][0]["text"])
        self.assertIn("broken", " ".join(run("server", "logs", self.dir, "--grep", "SCRIPT ERROR", code=0)["text"]))
        run("server", "restart", self.dir, code=0)
        self.assertIsNone(process.born(pid))
        self.assertEqual("quit", run("server", "stop", self.dir, code=0)["how"])
        self.assertEqual("stopped", run("server", "status", self.dir, code=0)["phase"])
        self.assertIn("not running", run("server", "run", "status", "--server", self.dir, code=2)["error"])

    def test_no_key_names_the_place(self):
        self.server(key="")
        d = run("server", "start", self.dir, code=2)
        self.assertIn(process.KEY_PAGE, d["fix"])
        self.assertIn("secrets.cfg, line 1", d["fix"])
        self.assertIn("licence key belongs in secrets.cfg", self._run_key())

    def _run_key(self) -> str:
        return run("server", "run", "sv_licenseKey abc", "--server", self.dir, code=2)["error"]

    def test_fatal_line_without_newline_ends_the_wait(self):
        self.server("fatal")
        t = time.time()
        d = run("server", "start", self.dir, "--wait", "300", code=1)
        self.assertLess(time.time() - t, 150)
        self.assertEqual(("failed", "the licence key is not valid"), (d["phase"], d["reason"]))
        self.assertFalse(process.state(self.dir)["running"])

    def test_a_silent_server_does_not_hang_the_command(self):
        self.server("hang")
        d = run("server", "start", self.dir, "--wait", "2", code=1)
        self.assertIn("still starting", d["note"])
        for _ in range(200):    # the keeper may still be on its way
            if child := process.state(self.dir).get("child"):
                break
            time.sleep(0.1)
        run("server", "stop", self.dir, code=0)
        self.assertIsNone(process.born(child))

    def test_a_server_that_ignores_quit_is_ended(self):
        self.server("deaf")
        pid = run("server", "start", self.dir, code=0)["pid"]
        self.assertNotEqual("quit", process.stop(self.dir, 1)["how"])
        self.assertIsNone(process.born(pid))

    def test_port_in_use(self):
        self.server()
        with socket.create_server(("127.0.0.1", self.port)):
            self.assertIn(f"port {self.port} is in use", run("server", "start", self.dir, code=2)["error"])

    def test_a_port_that_windows_keeps_is_not_blamed_on_a_program(self):
        self.server()
        refused = type("Refused", (OSError,), {"winerror": 10013})()
        with mock.patch.object(process.socket.socket, "bind", side_effect=refused):
            r = run("server", "start", self.dir, code=2)
        self.assertIn(f"Windows has reserved tcp port {self.port}", r["error"])
        self.assertIn("excludedportrange tcp", r["fix"])

    def test_the_server_dies_with_its_keeper(self):
        self.server()
        d = run("server", "start", self.dir, code=0)
        s = process.state(self.dir)
        process.kill_tree(s["keeper"], s["keeper_born"])
        until = time.time() + 10
        while process.born(d["pid"]) and time.time() < until:
            process.status(self.dir)
            time.sleep(0.1)
        self.assertIsNone(process.born(d["pid"]))

    def test_the_door_needs_the_token(self):
        self.server()
        run("server", "start", self.dir, code=0)
        with socket.create_connection(("127.0.0.1", process.state(self.dir)["control"]), timeout=5) as c:
            c.sendall(b'{"token": "wrong", "op": "run", "command": "quit"}\n')
            self.assertEqual(b"", c.recv(100))
        self.assertTrue(process.state(self.dir)["running"])

    def test_kill_tree_leaves_strangers_alone(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.assertFalse(process.kill_tree(p.pid, 1), "another process with that pid")
        self.assertIsNone(p.poll())


FAKE_DB = r"""
import os, re, socket, sys, time
from pathlib import Path
name, args = sys.argv[1], sys.argv[2:]
opt = dict(a[2:].split("=", 1) for a in args if a.startswith("--") and "=" in a)
if name == "mariadb-install-db":
    (Path(opt["datadir"]) / "mysql").mkdir(parents=True)
elif name == "mariadbd":
    data = Path(opt["datadir"])
    init = Path(opt["init-file"]).read_text()
    (data / "accounts.sql").write_text(init)
    assert opt["bind-address"] == "127.0.0.1"
    door = socket.create_server(("127.0.0.1", int(opt["port"])))
    door.settimeout(0.05)
    while not (data / "stop").exists():
        try: door.accept()[0].close()
        except OSError: pass
else:
    root = Path(os.environ["FAKE_DB"])
    if "'" + os.environ.get("MYSQL_PWD", "") + "'" not in (root / "accounts.sql").read_text():
        sys.exit("ERROR 1045 (28000): Access denied")
    if name == "mariadb-admin":
        (root / "stop").touch()
    elif name == "mariadb-dump":
        Path(opt["result-file"]).write_text("-- dump")
    elif "execute" not in opt:
        text = sys.stdin.read()
        (root / "last.sql").write_text(text)
        if "boom" in text:
            sys.exit("--------------\nERROR 1146 (42S02) at line 3: Table 'x.boom' doesn't exist")
        if "--xml" in args and "SELECT 1 AS a" in text:
            print('<?xml version="1.0"?>\n<resultset statement="q" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n<row><field name="a">1 &lt; 2</field><field name="b" xsi:nil="true" /></row>\n</resultset>')
        if "--xml" in args:
            print('<?xml version="1.0"?>\n<resultset statement="r" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n<row><field name="changed">2</field><field name="id">0</field><field name="t">jobs</field><field name="n">3</field></row>\n</resultset>')
"""


class Database(Temp):
    def test_connection_strings(self):
        a = database.parse_connection("mysql://fi%40vem:p%3Aw@localhost:3307/my_db?charset=utf8mb4")
        self.assertEqual(("localhost", 3307, "fi@vem", "p:w", "my_db"), tuple(a[k] for k in ("host", "port", "user", "password", "database")))
        b = database.parse_connection("server=10.0.0.2;port=3306;uid=me;password=x=y;database=d")
        self.assertEqual(("10.0.0.2", "me", "x=y", "d"), tuple(b[k] for k in ("host", "user", "password", "database")))
        self.assertRaises(ForgeError, database.parse_connection, "mysql://a:b@h:port/d")

    def test_statements(self):
        text = "-- a; b\nCREATE DATABASE x;\nUSE x;\nINSERT INTO t VALUES ('a;b\\'', \"c;\"); /* ; */\nDELIMITER //\nCREATE TRIGGER q BEGIN SET a = 1; END//\nDELIMITER ;\n\nSELECT 1"
        got = database.statements(text)
        self.assertEqual([2, 3, 4, 6, 9], [x[0] for x in got])
        self.assertTrue(got[3][3].endswith("END"))
        clean, dropped = database.portable(text)
        self.assertEqual(["CREATE DATABASE x", "USE x"], dropped)
        self.assertEqual([4, 6, 9], [x[0] for x in database.statements(clean)], "line numbers stay")

    def test_other_machines_and_missing_logins_are_refused(self):
        self.write("server.cfg", 'set mysql_connection_string "mysql://root:hunter2@db.example.com/live"\n')
        for args in (("query", "DROP TABLE users", "--server", self.dir), ("dump", self.dir), ("start", self.dir)):
            d = run("db", *args, code=2)
            self.assertIn("db.example.com", d["error"])
            self.assertNotIn("hunter2", json.dumps(d))
        self.write("server.cfg", 'set mysql_connection_string ""\n')
        self.assertIn("db start", run("db", "query", "SELECT 1", "--server", self.dir, code=2)["next"])

    def test_life_of_a_database(self):
        fake = self.write("fake_db.py", FAKE_DB)
        s = self.dir / "my server"
        self.write("my server/server.cfg", "exec secrets.cfg\n")
        self.write("my server/secrets.cfg", '# keep me\nsv_licenseKey ""\nset mysql_connection_string ""\n')
        self.write("my server/sql/01.sql", "CREATE DATABASE other;\nUSE other;\nCREATE TABLE a (id INT);\n")
        with (
            mock.patch.object(database, "tool", side_effect=lambda n: [sys.executable, str(fake), n]),
            mock.patch.object(database, "probe", return_value={"ready": True}),
            mock.patch.dict(os.environ, FAKE_DB=str(s / "mariadb")),
        ):
            port = free_port()
            d = run("db", "start", s, "--port", port, code=0)
            self.addCleanup(lambda: (s / "mariadb" / "stop").touch())
            self.assertEqual(("my_server", port, True), (d["database"], d["port"], d["seen_by_server"]))
            secrets = (s / "secrets.cfg").read_text()
            password = re.search(r"fivem:(\w{32})@127", secrets)[1]
            self.assertIn("# keep me", secrets)
            self.assertEqual(1, secrets.count("mysql_connection_string"))
            everything = json.dumps(d) + (s / ".fivemforge/database.json").read_text() + (s / ".fivemforge.json").read_text()
            self.assertNotIn(password, everything, "the password stands only in secrets.cfg")
            self.assertFalse((s / ".fivemforge/db-init.sql").exists())
            self.assertTrue(run("db", "start", s, code=0)["already"])
            run("db", "import", s, "sql/01.sql", code=0)
            self.assertNotIn("other", (s / "mariadb/last.sql").read_text())
            d = run("db", "query", "SELECT 1 AS a", "--server", s, code=0)
            self.assertEqual([{"a": "1 < 2", "b": None}], d["rows"])
            self.assertEqual(2, run("db", "query", "UPDATE jobs SET a = 1", "--server", s, code=0)["changed"])
            self.write("my server/sql/bad.sql", "\n\nSELECT boom;\n")
            self.assertIn("bad.sql:3: Table 'x.boom'", run("db", "import", s, "sql/bad.sql", code=2)["error"])
            self.assertEqual({"jobs": 3}, run("db", "status", s, code=0)["tables"])
            self.assertTrue(Path(run("db", "dump", s, code=0)["file"]).is_file())
            self.assertTrue(run("db", "stop", s, code=0)["clean"])
            self.assertFalse(run("db", "stop", s, code=0)["running"])

    def test_a_port_that_somebody_else_takes_first(self):
        """Two runs may see the same free port: the slower one goes on with the next."""
        tried = []

        def launch(data, port, who, grants, state):
            tried.append(port)
            if len(tried) == 1:
                raise database.PortTaken("port is taken")
            return {"port": port}

        who = {}
        with mock.patch.object(database, "_launch", side_effect=launch), mock.patch.object(database, "_port_free", return_value=True):
            self.assertEqual({"port": 4001}, database._launch_on(range(4000, 4005), self.dir, who, [], self.dir))
            self.assertEqual(4001, who["port"])
        self.assertTrue(database.TAKEN.search("[ERROR] Can't start server: Bind on TCP/IP port. Got error: 10048"))

    def test_the_login_of_a_readme_is_no_database(self):
        """An example line is replaced by `db start`, and a database that does not run is named as that."""
        self.write("server.cfg", "exec secrets.cfg\n")
        self.write("secrets.cfg", 'set mysql_connection_string "mysql://user:password@localhost/city"\n')
        with mock.patch.object(database, "_port_free", return_value=True):
            self.write("x.sql", "SELECT 1;\n")
            for args in (("query", "SELECT 1", "--server", self.dir), ("import", self.dir, "x.sql")):
                d = run("db", *args, code=2)
                self.assertRegex(d["error"], "not running")
                self.assertIn("db start", d["next"])
        with mock.patch.object(database, "_launch_on", side_effect=lambda ports, data, who, *_: who.update(port=3307) or {"port": 3307}), mock.patch.object(database, "tool"):
            self.assertEqual(3307, run("db", "start", self.dir, code=0)["port"])
        self.assertNotIn("user:password@", (self.dir / "secrets.cfg").read_text())

    @needs("sim")
    def test_check_in_the_dialect(self):
        good = self.write(
            "good.sql",
            "/*!40101 SET NAMES utf8mb4 */;\nCREATE TABLE IF NOT EXISTS shops (id INT AUTO_INCREMENT PRIMARY KEY, owner VARCHAR(60) NOT NULL, KEY owner (owner));\n",
        )
        with mock.patch.object(database, "probe", return_value={"ready": False}):
            d = run("db", "check", good, code=0)
            self.assertEqual(({"shops": 2}, False), (d["tables"], "second_run" in d))
            bad = self.write("bad.sql", "CREATE TABLE a (id INT, citizenid VARCHAR(50));\n\nINSERT INTO a (nope) VALUES (1);\n")
            d = run("db", "check", good, bad, code=1)
            self.assertEqual("bad.sql:3", d["errors"][0]["at"])
            self.assertEqual("bad.sql:1", d["second_run"]["fails"][0]["at"])
            self.assertIn("a.citizenid", d["hints"][0])
        self.assertIn("no SQL statement", run("db", "check", self.write("empty.sql", "-- nothing\n"), code=2)["error"])

    @needs("sim")
    def test_the_dialect_describes_columns_as_mariadb_does(self):
        sql = """CREATE TABLE p (id INT UNSIGNED AUTO_INCREMENT, name VARCHAR(50) NOT NULL DEFAULT 'it''s', data JSON, n BIGINT DEFAULT '5', price DECIMAL(10,2) NOT NULL DEFAULT 0.00,
          at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, kind ENUM('A','b'), on_ BOOL, note TEXT, parent INT UNSIGNED,
          PRIMARY KEY (id), UNIQUE KEY both_ (name, n), KEY note (note(20)), CONSTRAINT fk FOREIGN KEY (parent) REFERENCES p (id));"""
        d = database._simulated([(1, sql)])
        self.assertEqual([], d["errors"])
        got = {c["COLUMN_NAME"]: (c["COLUMN_TYPE"], c["IS_NULLABLE"], c["COLUMN_DEFAULT"], c["COLUMN_KEY"], c["EXTRA"]) for c in d["columns"]}
        self.assertEqual(
            {
                "id": ("int(10) unsigned", "NO", None, "PRI", "auto_increment"),
                "name": ("varchar(50)", "NO", "'it''s'", "MUL", ""),
                "data": ("longtext", "YES", "NULL", "", ""),
                "n": ("bigint(20)", "YES", "5", "", ""),
                "price": ("decimal(10,2)", "NO", "0.00", "", ""),
                "at": ("timestamp", "NO", "current_timestamp()", "", "on update current_timestamp()"),
                "kind": ("enum('A','b')", "YES", "NULL", "", ""),
                "on_": ("tinyint(1)", "YES", "NULL", "", ""),
                "note": ("text", "YES", "NULL", "MUL", ""),
                "parent": ("int(10) unsigned", "YES", "NULL", "MUL", ""),
            },
            got,
        )
        self.assertEqual(20, next(i["SUB_PART"] for i in d["indexes"] if i["INDEX_NAME"] == "note"))
        self.assertIn("fk", {i["INDEX_NAME"] for i in d["indexes"]}, "a foreign key brings its own index")

    @needs("sim")
    def schemas(self) -> dict:
        """The schemas of the installed frameworks, and one with every kind of column and key."""
        found = {name: [frameworks.root() / f for f in files] for name, files in create.SQL.items() if frameworks.probe(name)["ready"]}
        return {**found, "dialect": [FIXTURES / "live" / "dialect.sql"]}

    def test_framework_schemas_run_in_the_dialect(self):
        for name, files in self.schemas().items():
            with self.subTest(name), mock.patch.object(database, "probe", return_value={"ready": False}):
                self.assertEqual([], database.check(files)["errors"])

    def verdicts(self) -> list[tuple[str, str | None]]:
        """[(sql, part of the error or None)]: typical mistakes in schema files, and look-alikes that are fine."""
        found = []
        for line in (FIXTURES / "live" / "verdicts.sql").read_text(encoding="utf-8").splitlines():
            sql, _, error = line.partition(" -- ! ")
            found.append((sql, error or None))
        return found

    def judge(self, sql: str, expected: str | None, errors: list[dict]) -> None:
        said = " | ".join(e["message"] for e in errors)
        if expected is None:
            self.assertEqual("", said, sql)
        else:
            self.assertRegex(said, "(?i)" + re.escape(expected).replace("Incorrect\\ date", "Incorrect date(time)?"), sql)
            self.assertEqual(1, len(errors), sql)

    @needs("sim")
    def test_typical_mistakes_are_refused(self):
        cases = self.verdicts()
        self.assertGreater(len(cases), 60)
        for sql, expected in cases:
            with self.subTest(sql):
                self.judge(sql, expected, database._simulated([(1, s) for *_, s in database.statements(sql)])["errors"])

    @unittest.skipUnless(ready("mariadb"), "fivemforge setup mariadb")
    def test_mariadb_gives_the_same_verdicts(self):
        with database.scratch() as who:
            for sql, expected in self.verdicts():
                errors, _ = database.run_script(who, "DROP DATABASE forge_check; CREATE DATABASE forge_check; USE forge_check;\n" + sql)
                with self.subTest(sql):
                    self.judge(sql, expected, errors)

    @unittest.skipUnless(ready("mariadb") and ready("sim"), "fivemforge setup mariadb sim")
    def test_the_dialect_agrees_with_mariadb(self):
        for name, files in self.schemas().items():
            with self.subTest(name):
                d = database.check(files)
                self.assertTrue(d["simulator_agrees"], d.get("differences"))


class Profile(Temp):
    def trace(self, name: str, shop_us: int) -> Path:
        rows = []

        def e(name, ph, ts, tid=1, cat="blink.user_timing"):
            rows.append({"name": name, "ph": ph, "ts": ts, "tid": tid, "pid": 1, "cat": cat})

        for t in range(10):
            at = t * 50_000
            e("BeginFrame", "I", at, cat="disabled-by-default-devtools.timeline.frame")
            e("tick (shop)", "B", at)
            e("thread @shop/server.lua[3..9]", "B", at)
            e("ref call (bank)", "B", at + 100)
            e("ref call (bank)", "E", at + 1100)
            e("thread @shop/server.lua[3..9]", "E", at + 100 + shop_us)
            e("tick (shop)", "E", at + 100 + shop_us)
        e("tick (late)", "B", 600_000)
        return self.write(name, json.dumps({"traceEvents": rows}))

    def test_own_time_excludes_the_exports_of_others(self):
        d = run("profile", self.trace("a.json", 3000), code=0)
        rows = {r["resource"]: r for r in d["resources"]}
        self.assertEqual((10, 1.0, 2.1), (d["ticks"], rows["bank"]["mean_ms"], rows["shop"]["mean_ms"]))
        self.assertEqual(3.1, d["all"]["mean_ms"])
        self.assertIn("thread @shop/server.lua[3..9]", [s["section"] for s in d["sections"]])
        self.assertIn("1 sections", d["note"])
        only = run("profile", self.trace("a.json", 3000), "--resource", "bank", code=0)
        self.assertEqual({"bank"}, {s["resource"] for s in only["sections"]})

    def test_compare_and_bad_input(self):
        d = run("profile", self.trace("b.json", 13000), "--compare", self.trace("a.json", 3000), code=0)
        self.assertEqual(("shop", 10.0), (d["resources"][0]["resource"], d["resources"][0]["change_ms"]))
        run("profile", self.dir / "none.json", code=2)
        self.assertIn("not JSON", run("profile", self.write("x.json", "{"), code=2)["error"])
        self.assertIn("no FiveM profiler recording", run("profile", self.write("y.json", "{}"), code=2)["error"])
        self.assertIn("not in this recording", run("profile", self.trace("a.json", 3000), "--resource", "nope", code=2)["error"])


class Data(unittest.TestCase):
    def test_every_rule_is_registered_once(self):
        lint.load()
        self.assertTrue(set(cfg.RULES) | {"ADVISORY"} <= set(lint.RULES))

    def test_pins_are_complete(self):
        for edition, pin in artifacts.PINS.items():
            self.assertRegex(pin["windows" if "windows" in pin else artifacts.OS][1], r"^[0-9a-f]{64}$", edition)
        for url, sha in database.PINS.values():
            self.assertRegex(sha, r"^[0-9a-f]{64}$")
            self.assertIn(database.VERSION, url)

    def test_compare_schemas(self):
        a = {"columns": [{"TABLE_NAME": "t", "COLUMN_NAME": "a", "COLUMN_TYPE": "int(11)"}], "indexes": [], "links": []}
        b = {
            "columns": [
                {"TABLE_NAME": "T", "COLUMN_NAME": "a", "COLUMN_TYPE": "int(10)"},
                {"TABLE_NAME": "t", "COLUMN_NAME": "b", "COLUMN_TYPE": "text"},
            ],
            "indexes": [],
            "links": [],
        }
        got = database.compare(a, b)
        self.assertIn("column t.b: only in MariaDB", got)
        self.assertTrue(any("simulator 'int(11)', MariaDB 'int(10)'" in x for x in got))


if __name__ == "__main__":
    unittest.main()

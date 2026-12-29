"""survey on a small server written here, and on the genuine QBCore sources."""
import unittest
from unittest import mock

from support import FRAMEWORKS, Temp, needs, run


class Survey(Temp):
    def setUp(self):
        super().setUp()
        res = "resources/"
        self.write("server.cfg", 'set mysql_connection_string "mysql://u:verysecret@localhost/db" # note\nsv_maxClients 32\nensure [core]\nensure jobs\n'
                                 'ensure ghost\nexec missing.cfg\nexec more.cfg\n')
        self.write("more.cfg", "ensure cars # last\n")
        self.resource(res + "[core]/qb-core", {"server.lua": "exports('GetCoreObject', function() end)\nTriggerEvent('core:ready')\n"})
        self.resource(res + "[jobs]/jobs", {
            "server.lua": "local QBCore = exports['qb-core']:GetCoreObject()\nAddEventHandler('core:ready', print)\nRegisterNetEvent('jobs:pay', function() end)\n"
                          "MySQL.query('SELECT * FROM `players` JOIN jobs_log ON 1', {})\nlib.addCommand({'duty', 'd'}, {}, print)\n",
            "client.lua": "TriggerServerEvent('jobs:pay')\nTriggerServerEvent('jobs:nobody')\n"}, "dependency 'oxmysql'")
        self.resource(res + "[cars]/cars", {"stream/adder.ytd": "x", "vehicles.meta": "<modelName>mycar</modelName>"}, "data_file 'VEHICLE_METADATA_FILE' 'vehicles.meta'")
        self.resource(res + "[cars]/cars2", {"stream/sub/ADDER.ytd": "x", "vehicles.meta": "<modelName>MyCar</modelName>",
                                             "server.lua": "RegisterCommand('duty', print)\n"})

    def test_overview(self):
        r = run("survey", self.dir, code=0)
        self.assertEqual(r["roles"], {"framework": "qb-core 1.0.0"})
        self.assertEqual(r["starts"]["order"], ["qb-core", "jobs", "ghost", "cars"])
        self.assertEqual((r["not_on_disk"], r["never_started"]["items"]), (["ghost"], ["cars2"]))
        self.assertEqual(r["missing_dependencies"], {"oxmysql": ["jobs"]})
        self.assertNotIn("verysecret", str(r))
        self.assertIn("missing.cfg", r["missing_cfg_files"][0])

    def test_folders_the_project_leaves_out(self):
        self.resource("resources/[old]/jobs", {"server.lua": "CreateThread(function() end)\n"})
        self.assertIn("jobs", str(run("survey", self.dir, "--clashes")["clashes"]))
        self.write(".fivemforge.json", '{"ignore_dirs": ["resources/[old]"]}')
        r = run("survey", self.dir, code=0)
        self.assertEqual((r["resources"], r["left_out"]["names"]), (4, ["jobs"]))
        self.assertEqual(4, run("check", self.dir)["resources"])
        named = run("survey", self.dir / "resources/[old]", code=0)  # a person who names it wants to see it
        self.assertEqual((named["resources"], "left_out" in named), (1, False))
        self.write(".fivemforge.json", '{"ignore_dirs": ["resources"]}')
        self.assertIn("leaves out", run("survey", self.dir, code=2)["error"])

    def test_a_file_that_disappears_while_it_is_read(self):
        with mock.patch("fivemforge.commands.surveying.locate", side_effect=FileNotFoundError(2, "No such file", "x/server.lua")):
            r = run("survey", self.dir, code=2)
        self.assertIn("x/server.lua", r["error"])
        self.assertIn("ignore_dirs", r["fix"])

    def test_a_dependency_in_the_next_folder_is_not_missing(self):
        """A [category] is surveyed alone: what it needs lies beside it, or comes with the server."""
        self.resource("resources/[standalone]/oxmysql", {"server.js": "1"})
        self.resource("resources/[jobs]/chatty", {"server.lua": "print(1)"}, "dependencies { 'oxmysql', 'yarn', 'nowhere' }")
        r = run("survey", self.dir / "resources/[jobs]", code=0)
        self.assertEqual({"nowhere": ["chatty"]}, r["missing_dependencies"])
        self.assertEqual({"[standalone]": ["oxmysql"]}, r["needs_from_beside"])

    def test_clashes(self):
        r = run("survey", self.dir, "--clashes", code=1)
        self.assertEqual({(c["kind"], c["name"]) for c in r["clashes"]}, {("streamed file", "adder.ytd"), ("vehicle model", "mycar"), ("command", "/duty")})

    def test_every_pair_that_clashes_is_shown(self):
        """The default answer has one row for each group of resources, not one for each file."""
        for i in range(25):
            for one in ("a", "b"):
                self.resource(f"resources/{one}{i}", {"stream/x%d.ytd" % i: "x", "stream/y%d.ytd" % i: "x", "server.lua": f"RegisterCommand('c{i}', print)\n"})
        r = run("survey", self.dir, code=0)["clashes"]
        self.assertEqual((27, 27), (r["total"], len(r["items"])))
        self.assertIn({"in": ["a7", "b7"], "meet_in": {"streamed file": "x7.ytd, y7.ytd", "command": "/c7"}}, r["items"])

    def test_two_copies_of_a_resource_are_compared(self):
        for where, extra in (("[live]", "print(2)"), ("[old]", "print(1)")):
            self.resource(f"resources/{where}/twin", {"server.lua": "print(1)"})
            self.resource(f"resources/{where}/shop", {"server.lua": "print(1)", "config.lua": extra, **({"new.lua": "x"} if where == "[live]" else {})})
        rows = run("survey", self.dir, "--clashes", code=1)["clashes"]
        copies = next(x for x in rows if x["kind"] == "resource name")["copies"]
        self.assertEqual({"twin": "identical", "shop": "different: config.lua; not in every copy: new.lua"}, copies)
        first = run("survey", self.dir, code=0)["clashes"]["items"][0]
        self.assertIn("twin (identical)", first["meet_in"]["resource name"])

    def test_one_resource_event_and_table(self):
        r = run("survey", self.dir, "--resource", "JOBS", code=0)
        self.assertEqual(r["calls_exports_of"], {"qb-core": ["GetCoreObject"]})
        self.assertEqual(r["events_from_others"], {"core:ready": ["qb-core"]})
        self.assertEqual(r["events_nobody_handles"], ["jobs:nobody"])
        self.assertEqual((r["commands"], r["tables"]), (["d", "duty"], ["jobs_log", "players"]))
        self.assertEqual(run("survey", self.dir, "--table", "players")["used_by"], ["jobs"])
        self.assertEqual([p["does"] for p in run("survey", self.dir, "--event", "jobs:pay")["places"]], ["sends", "listens"])
        self.assertIn("names on disk", run("survey", self.dir, "--resource", "nope", code=2)["fix"])

    def test_ox_lib_343_warning_on_custom_core_provide(self):
        sub = self.dir / "ox_case"
        self.write("ox_case/resources/ox_lib/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nversion '3.43.2'\nshared_script 'shared.lua'\n")
        self.write("ox_case/resources/ox_lib/shared.lua", "return 1\n")
        self.write("ox_case/resources/my_core/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nprovide 'qb-core'\nserver_script 'server.lua'\n")
        self.write("ox_case/resources/my_core/server.lua", "return 1\n")
        r = run("survey", sub, code=0)
        self.assertIn("ox_lib_warning", r)
        self.assertIn("my_core", r["ox_lib_warning"]["custom_cores"])

        # Does NOT fire on ox_lib 3.42.2
        self.write("ox_case/resources/ox_lib/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nversion '3.42.2'\nshared_script 'shared.lua'\n")
        r_old = run("survey", sub, code=0)
        self.assertNotIn("ox_lib_warning", r_old)

        # Does NOT fire for genuine qb-core even on 3.43.2
        self.write("ox_case/resources/ox_lib/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nversion '3.43.2'\nshared_script 'shared.lua'\n")
        self.write("ox_case/resources/my_core/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n")
        self.write("ox_case/resources/qb-core/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nversion '1.3.0'\nserver_script 'server.lua'\n")
        self.write("ox_case/resources/qb-core/server.lua", "return 1\n")
        r_real = run("survey", sub, code=0)
        self.assertNotIn("ox_lib_warning", r_real)

    def test_spaced_resource_folder_warning(self):
        clean = run("survey", self.dir, code=0)
        self.assertNotIn("spaced_resources", clean)

        spaced_dir = self.resource("resources/[maps]/some map v1.1", {"server.lua": "return 1\n"})
        r = run("survey", self.dir, code=0)
        self.assertIn("spaced_resources", r)
        self.assertEqual(r["spaced_resources"]["names"], ["some map v1.1"])
        self.assertIn("refresh", r["spaced_resources"]["note"])
        self.assertIn("%20", r["spaced_resources"]["note"])

        chk_spaced = run("check", spaced_dir, code=0)
        rules_spaced = [f["rule"] for f in chk_spaced["findings"]]
        self.assertIn("RESOURCE-SPACE", rules_spaced)

        parent_spaced = self.resource("parent with space/clean_res", {"server.lua": "return 1\n"})
        chk_clean = run("check", parent_spaced, code=0)
        rules_clean = [f["rule"] for f in chk_clean["findings"]]
        self.assertNotIn("RESOURCE-SPACE", rules_clean)


class Real(unittest.TestCase):
    @needs("qbcore")
    def test_qbcore(self):
        r = run("survey", FRAMEWORKS / "qbcore", code=0)
        self.assertTrue(r["roles"]["framework"].startswith("qb-core"))
        self.assertGreater(r["tables"], 3)


if __name__ == "__main__":
    unittest.main()

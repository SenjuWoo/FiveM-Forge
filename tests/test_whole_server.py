"""A server folder in the simulator: what server.cfg starts, in its order, with its convars and rights; and specs of many resources."""
import json
import unittest

from support import FRAMEWORKS, Temp, needs, run

CFG = """
set shop:tax 7
setr shop:title "The Shop"
set bot:webhook "https://hooks.example.com/services/abcdef"
add_ace group.admin shop.close allow
add_principal identifier.fivem:1001 group.admin
ensure shop
ensure [jobs]
set shop:late 1
"""
SHOP = """
print(('tax %s late %s hook %s'):format(GetConvar('shop:tax', '-'), GetConvar('shop:late', '-'), GetConvar('bot:webhook', '-')))
RegisterNetEvent('shop:close', function() print(IsPlayerAceAllowed(source, 'shop.close') and 'closed' or 'refused') end)
"""


@needs("sim")
class WholeServer(Temp):
    def server(self, cfg=CFG, **resources):
        (self.dir / "server.cfg").write_text(cfg, encoding="utf-8")
        for path, files in {"[local]/shop": {"server.lua": SHOP}, **resources}.items():
            self.put("resources/" + path, files)
        return self.dir

    def put(self, path, files):
        folder = self.dir / path
        for name, text in files.items():
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).write_text(text, encoding="utf-8")
        if not (folder / "fxmanifest.lua").is_file():
            (folder / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n", encoding="utf-8")

    def started(self, out):
        return [r["resource"] for r in out["resources"] if r["side"] == "server"]

    def test_it_starts_what_server_cfg_says(self):
        self.server(**{"[jobs]/taxi": {"server.lua": "print('taxi')"}, "[old]/bank": {"server.lua": "error('not started')"}})
        out = run("boot", self.dir, code=0)
        self.assertEqual(["shop", "taxi"], self.started(out))
        self.assertEqual(["bank"], out["not_started"]["resources"])
        self.assertIn("shop@server: tax 7 late - hook https://hooks.example.com/hidden", out["log"])

    def test_a_convar_from_the_command_line_wins(self):
        self.assertIn("shop@server: tax 9 late - hook https://hooks.example.com/hidden", run("boot", self.server(), "--set", "shop:tax=9", code=0)["log"])
        self.assertIn("NAME=VALUE", run("boot", self.dir, "--set", "nonsense", code=2)["error"])

    def test_the_hint_of_one_resource_is_not_the_framework_of_the_server(self):
        self.server(**{"[jobs]/taxi": {"server.lua": "print('taxi')", ".fivemforge.json": json.dumps({"framework": "qbox"})}})
        out = run("boot", self.dir, code=0)
        self.assertNotIn("framework", out)
        self.assertEqual(["shop", "taxi"], self.started(out))

    @needs("libs")
    def test_a_missing_dependency_is_an_error_and_the_rest_still_runs(self):
        self.server(**{"[jobs]/taxi": {"server.lua": "print('taxi')", "fxmanifest.lua":
                       "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\ndependencies { 'ox_lib', 'nowhere' }\n"}})
        out = run("boot", self.dir, code=1)
        said = {e["message"]: e["fix"] for e in out["errors"]}
        self.assertIn("fivemforge server add", said["Could not find dependency ox_lib for resource taxi."])
        self.assertIn("Could not find dependency nowhere for resource taxi.", said)
        self.assertIn("ox_lib", out["not_in_this_server"]["resources"])
        self.assertIn("taxi@server: taxi", out["log"])
        got = run("check", self.dir, "--rule", "CFG-DEPENDENCY", code=1)["findings"]
        self.assertEqual({"server.cfg:8"}, {f["at"].split("/", 1)[1] for f in got})

    def test_who_is_turned_away_is_named_and_may_try_again(self):
        self.server(**{"[jobs]/gate": {"server.lua": """
            local open = false
            RegisterCommand('letin', function() open = true end, true)
            AddEventHandler('playerConnecting', function(_, _, d) d.defer() Wait(0) if open then d.done() else d.done('invited only') end end)"""}})
        out = run("boot", self.dir)
        self.assertEqual((0, "invited only"), (out["players"]["joined"], out["players"]["refused"]["says"]))
        self.assertIn("--run", out["next"])
        self.assertEqual({"joined": 2}, run("boot", self.dir, "--players", 2, "--run", "letin", code=0)["players"])

    def test_specs_of_every_resource_and_of_the_server(self):
        self.server(**{"[jobs]/taxi": {"server.lua": "exports('fare', function() return 5 end)", "tests/_shared.lua": "function fare(sim) return sim:export('taxi', 'fare') end",
                                       "tests/fare_spec.lua": "it('has a fare', function() expect(fare(Sim.new())):is(5) end)"}})
        self.put("tests", {"all_spec.lua": """
            it('gives the owner his right', function()
              local sim = Sim.new({ convars = { ['shop:tax'] = '3' } })
              sim:join():emit('shop:close')
              expect(sim:log('closed')):count(1)
              expect(sim:log('tax 3')):count(1)
              expect(sim:export('taxi', 'fare')):is(5)
            end)"""})
        (self.dir / "tests/fxmanifest.lua").unlink()
        out = run("test", self.dir, code=0)
        self.assertEqual({"resources/[jobs]/taxi": "1 passed", "the whole server": "1 passed"}, out["resources"])
        self.assertEqual(1, run("test", self.dir / "tests/all_spec.lua", code=0)["passed"])

    def test_strict_state_bags(self):
        self.server(cfg="setr sv_stateBagStrictMode true\nensure shop\nensure talk\n", **{"[jobs]/talk": {
            "client.lua": "LocalPlayer.state:set('range', {\n  far = 3 }, true)\nLocalPlayer.state:set('mine', 1, false)\n"
                          "print(LocalPlayer.state.range == nil, LocalPlayer.state.mine)",
            "fxmanifest.lua": "fx_version 'cerulean'\ngame 'gta5'\nclient_script 'client.lua'\n"}})
        out = run("boot", self.dir, code=0)
        self.assertIn("talk@client1: true\t1", out["log"])
        got = run("check", self.dir, "--rule", "CFG-STRICT")["findings"]
        self.assertEqual(["talk writes states from the client, which strict mode refuses: range"], [f["message"] for f in got])

    @needs("libs")
    def test_add_brings_a_library_with_all_it_needs(self):
        self.server(cfg="exec secrets.cfg\nensure shop\nensure [local]\n")
        before = (self.dir / "server.cfg").read_text()
        plan = run("server", "add", self.dir, "ox_inventory", "--dry-run", code=0)
        self.assertEqual(before, (self.dir / "server.cfg").read_text())
        out = run("server", "add", self.dir, "ox_inventory", code=0)
        self.assertEqual(plan["added"], out["added"])
        self.assertEqual({"oxmysql", "ox_lib", "cfxlua-require", "ox_inventory"}, set(out["added"]))
        rows = (self.dir / "server.cfg").read_text().splitlines()
        self.assertLess(rows.index("ensure ox_lib"), rows.index("ensure shop"))
        self.assertLess(rows.index("ensure shop"), rows.index("ensure ox_inventory"))
        self.assertEqual([], run("check", self.dir, "--rule", "CFG-DEPENDENCY", code=0)["findings"])
        self.assertEqual({}, run("server", "add", self.dir, "ox_lib", code=0)["added"])
        self.assertIn("github.com", run("server", "add", self.dir, "pma-voice", code=2)["fix"])

    def test_a_spec_that_belongs_nowhere(self):
        (self.dir / "x_spec.lua").write_text("it('x', function() end)")
        self.assertIn("not inside a resource or a server", run("test", self.dir / "x_spec.lua", code=2)["error"])

    def test_parallel_specs_and_zero_test_file_failure(self):
        self.server()
        for i in range(4):
            self.put("tests", {f"p{i}_spec.lua": f"it('passes {i}', function() expect({i}):is({i}) end)\n"})
        (self.dir / "tests/fxmanifest.lua").unlink()
        ok = run("test", self.dir / "tests", code=0)
        self.assertEqual(ok["passed"], 4)
        self.assertEqual(ok["failed"], 0)
        # Adding a spec file with 0 tests must fail the run and name the file.
        self.put("tests", {"empty_spec.lua": "-- no tests here\n"})
        bad = run("test", self.dir / "tests", code=1)
        self.assertFalse(bad["ok"])
        self.assertGreaterEqual(bad["failed"], 1)
        self.assertIn("empty_spec.lua", str(bad.get("failures")))

    @needs("libs", "qbox")
    def test_a_resource_takes_the_framework_of_its_server(self):
        import shutil
        self.server(cfg='setr inventory:framework "qbx"\nensure qbx_core\nensure shop\n')
        shutil.copytree(FRAMEWORKS / "qbox/qbx_core", self.dir / "resources/[qbx]/qbx_core")
        (self.dir / "resources/[local]/shop/.fivemforge.json").write_text('{"framework": "esx"}')
        self.assertEqual("qbox", run("boot", self.dir / "resources/[local]/shop", "--players", 0, "--seconds", 1)["framework"])


if __name__ == "__main__":
    unittest.main()

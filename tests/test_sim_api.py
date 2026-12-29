"""The test API: fixtures/simulator proves each behaviour in Lua, the guides `testing` and `test-api` say nothing that does not run."""
import json
import re
import sys
import unittest

from support import FIXTURES, ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import guides, scaffold  # noqa: E402

GUIDE_MANIFEST = """fx_version 'cerulean'
game 'gta5'
version '1.0.0'
shared_script '@ox_lib/init.lua'
ui_page 'web/index.html'
file 'web/index.html'
client_script 'client/main.lua'
server_scripts { '@oxmysql/lib/MySQL.lua', 'server/main.lua' }
dependencies { 'ox_lib', 'oxmysql', 'ox_inventory', 'qbx_core' }
"""


@needs("sim")
class Behaviour(Temp):
    def test_world_without_a_framework(self):
        self.assertGreaterEqual(run("test", FIXTURES / "simulator", code=0)["passed"], 17)

    @needs("libs", "esx", "qbcore", "qbox", "ox", "nd")
    def test_people_on_every_framework(self):
        for framework in ("esx", "qbcore", "qbox", "ox", "nd"):
            with self.subTest(framework):
                r = run("test", FIXTURES / "simulator", "--framework", framework, code=0)
                self.assertGreaterEqual(r["passed"], 20)
                self.assertEqual(r["framework"], framework)

    def test_print_reaches_the_answer(self):
        folder = self.resource("talk", {"server.lua": "Value = 1\n"})
        self.write("talk/tests/a_spec.lua", "it('talks', function() Sim.new() print('seen', 42) end)\n")
        self.assertIn("42", str(run("test", folder, code=0)["output"]))

    def test_coverage_lists_the_resource_under_test_only(self):
        self.resource("lib", {"server.lua": "exports('one', function() return 1 end)\n"})
        folder = self.resource("user", {"server.lua": "Value = exports.lib:one()\n"}, "dependency 'lib'")
        self.write("user/tests/a_spec.lua", "it('asks', function() expect(Sim.new():eval('user', 'return Value')):is(1) end)\n")
        r = run("test", folder, "--coverage", "--lib", self.dir, code=0)
        self.assertEqual({c["file"].split("/")[0] for c in r["coverage"]} & {"lib"}, set())

    def test_tests_in_another_language_are_named(self):
        folder = self.resource("ts", {})
        self.write("ts/package.json", '{"scripts": {"test": "node --test"}}')
        r = run("test", folder, code=2)
        self.assertIn("Lua only", r["error"])
        self.assertTrue(r["next"].endswith("npm ci && npm test"), r["next"])
        folder = self.resource("cs", {})
        self.write("cs/Cs.slnx", "<Solution />")
        self.assertTrue(run("test", folder, code=2)["next"].endswith("dotnet test"))
        self.assertEqual(run("test", self.resource("none", {}), code=2)["next"], "fivemforge guide testing")
        r = run("test", self.resource("typo", {"tests/a_spec.lua": "it('x', function() Sim.new({ itmes = { 'bread' } }) end)"}), code=1)
        self.assertRegex(json.dumps(r), "no option .{1,3}itmes.*items, jobs")

    def test_a_client_hears_who_comes_and_who_leaves(self):
        client = "for _, name in ipairs({ 'onPlayerJoining', 'onPlayerDropped' }) do\n  RegisterNetEvent(name, function(id, who) print(name, id, who) end)\nend\n"
        spec = """it('hears it', function()
            local sim = Sim.new()
            sim:join('Ann')
            local bob = sim:join('Bob')
            sim:advance(200)
            expect(sim:log('onPlayerJoining.*Bob')):count(1)
            bob:drop('Quit')
            sim:advance(200)
            expect(sim:log('onPlayerDropped.*Bob')):count(1)
        end)"""
        run("test", self.resource("ears", {"client.lua": client, "tests/a_spec.lua": spec}), code=0)
        deaf = run("test", self.resource("deaf", {"client.lua": "print(1)\n", "tests/a_spec.lua": spec.replace("count(1)", "count(0)")}), code=0)
        self.assertNotIn("unhandled", deaf, "nobody has to listen")

    def test_a_mock_of_an_object_native_takes_a_table(self):
        client = "AddEventHandler('pool:ask', function()\n  local list = GetGamePool('CVehicle')\n  Pool, First = #list, list[1]\nend)\n"
        spec = """it('packs a table the mock returns', function()
            local sim = Sim.new()
            local ann = sim:join('Ann')
            sim:mock('GetGamePool', function(pool) return { 9001 } end)
            ann:eval('pool', "TriggerEvent('pool:ask')")
            expect(ann:eval('pool', 'return Pool')):is(1)
            expect(ann:eval('pool', 'return First')):is(9001)
        end)
        it('takes a table as the value itself', function()
            local sim = Sim.new()
            local ann = sim:join('Ann')
            sim:mock('GetGamePool', { 9002 })
            ann:eval('pool', "TriggerEvent('pool:ask')")
            expect(ann:eval('pool', 'return First')):is(9002)
        end)"""
        run("test", self.resource("pool", {"client.lua": client, "tests/a_spec.lua": spec}), code=0)

    def test_a_player_gets_another_name(self):
        server = "AddEventHandler('onPlayerNameChanged', function(old, new) print('renamed', source, old, new) end)\n"
        spec = """it('renames', function()
            local sim = Sim.new()
            local ann = sim:join('Ann')
            expect(sim:eval('names', 'SetPlayerName(...)', ann.id, 'Beth')):is(1)
            expect(sim:eval('names', 'SetPlayerName(...)', ann.id, 'Beth')):is(false)
            expect(sim:eval('names', 'GetPlayerName(...)', ann.id)):is('Beth')
            sim:advance(100)
            expect(sim:log('renamed.*Ann.*Beth')):count(1)
        end)"""
        run("test", self.resource("names", {"server.lua": server, "tests/a_spec.lua": spec}), code=0)

    @needs("ox", "libs")
    def test_using_an_item_that_no_script_handles_says_so(self):
        spec = """local sim, p
        it('is told', function()
            sim = Sim.new({ items = { 'rod', { name = 'net', ox = "server = { export = 'fisher.use' }" } } })
            p = sim:join('Ann'):login({ items = { rod = 1, net = 1 } })
            p:use('net')
            expect(sim:warnings('did nothing')):count(0)
            p:use('rod')
            expect(sim:warnings('names no script')):count(1)
            p:use('bread')
            expect(sim:warnings('has none')):count(1)
        end)"""
        res = self.resource("fisher", {"server.lua": "exports('use', function(event) if event == 'usingItem' then return false end end)\n", "tests/a_spec.lua": spec},
                            "dependencies { 'ox_core', 'ox_inventory' }")
        run("test", res, "--framework", "ox", code=0)


def guide_blocks() -> list[str]:
    return [b for t in ("testing", "testing-hard-cases") for b in re.findall(r"^```lua\n(.*?)^```", guides.guides()[t]["body"], re.S | re.M)]


class Guides(Temp):
    @needs("sim")
    def test_the_setup_file_of_the_guide_brings_players_in(self):
        code, = [b for b in guide_blocks() if b.startswith("-- enter.lua")]
        run("new", "framework", "core", "--in", self.dir, code=0)
        r = run("boot", self.dir / "[core]", "--players", 2, "--setup", self.write("enter.lua", code), code=0)
        self.assertEqual({"joined": 2, "with_a_character": 2}, r["players"])

    @needs("sim", "libs", "qbox")
    def test_every_example_of_the_testing_guide_runs(self):
        blocks = [b for b in guide_blocks() if not b.startswith("-- enter.lua")]
        for code in blocks:
            place = re.match(r"-- (client|server|tests/\S+)", code)
            self.assertTrue(place, code[:80])
            rel = place[1] if place[1].startswith("tests/") else f"{place[1]}/main.lua"
            self.write(f"cards/{rel}", code.replace("{{resource}}", "cards"))
        self.write("cards/fxmanifest.lua", GUIDE_MANIFEST)
        self.write("cards/web/index.html", "<!doctype html><title>cards</title>")
        r = run("test", self.dir / "cards", code=0)
        self.assertEqual(r["passed"], sum(len(re.findall(r"^it\(", b, re.M)) for b in blocks))

    @needs("sim")
    def test_every_name_of_the_reference_exists(self):
        body = guides.guides()["test-api"]["body"]
        names = {who: sorted(set(re.findall(rf"\b{who}:(\w+)", body))) for who in ("sim", "p")}
        matchers = sorted(set(re.findall(r"`:(\w+)\(", body)))
        self.assertGreater(len(names["sim"]) + len(names["p"]) + len(matchers), 90)
        folder = self.resource("names", {"server.lua": "Value = 1\n"})
        checks = [f"    expect(type({who}.{n}), '{who}.{n}'):is('function')\n" for who, ns in (*names.items(), ("e", matchers)) for n in ns]
        start = "it('has them', function()\n    local sim = Sim.new()\n    local p, e = sim:join('Ann'), expect(1)\n"
        self.write("names/tests/a_spec.lua", start + "".join(checks) + "end)\n")
        self.assertEqual(run("test", folder, code=0)["passed"], 1)


class Scaffold(unittest.TestCase):
    """What the templates of this repo use and a broken renderer would only show as odd text."""

    def test_conditions(self):
        text = "a\n--@if x=1&y!=2\nb\n--@else if y=2\nc\n--@else\nd\n--@end\ne"
        self.assertEqual(scaffold.render(text, {"x": "1", "y": "3"}), "a\nb\ne")
        self.assertEqual(scaffold.render(text, {"x": "1", "y": "2"}), "a\nc\ne")
        self.assertEqual(scaffold.render(text, {"x": "0", "y": "3"}), "a\nd\ne")

    def test_an_empty_value_can_be_asked_for(self):
        text = "--@if author!=\nauthor '{{author}}'\n--@end\nend"
        self.assertEqual(scaffold.render(text, {"author": ""}), "end")
        self.assertEqual(scaffold.render(text, {"author": "me"}), "author 'me'\nend")

    def test_shared_parts_leave_out_what_the_template_does_not_use(self):
        made, _ = scaffold.files("shop", "demo", {"framework": "esx"})
        self.assertIn("server/guard.lua", made)
        adapter = next(made[f].decode() for f in made if f.startswith("server/framework/") and b"ESX" in made[f])
        self.assertNotIn("@if", adapter)
        self.assertNotIn("setDuty", adapter)


class NextSteps(Temp):
    def test_the_chosen_option_is_filled_in(self):
        r = run("new", "csharp", "demo", "--in", self.dir / "with space", "--set", "edition=enhanced", code=0)
        check = next(x for x in r["next"] if "check" in x)
        self.assertTrue(check.endswith("--edition enhanced"), check)
        self.assertEqual(check.count('"'), 2)


class Answers(Temp):
    """What `test` says about specs that ran, did not run, or are not there."""

    @needs("sim")
    def test_a_filter_leaves_out_other_files_and_not_the_result(self):
        res = self.resource("demo", {"tests/a_spec.lua": "it('opens', function() end)\n", "tests/b_spec.lua": "it('closes', function() expect(1).toBe(2) end)\n"})
        self.assertEqual(1, run("test", res, "--filter", "opens", code=0)["passed"])
        bad = run("test", res, code=1)
        self.assertIn("--filter closes", bad["next"])
        self.assertIn("no test matched", run("test", res, "--filter", "sings", code=1)["note"])

    def test_without_specs_everything_can_still_be_used_once(self):
        r = run("test", self.resource("demo", {"server.lua": "print(1)\n"}), code=2)
        self.assertTrue(r["next"].endswith("--run"), r["next"])

    @needs("sim", "esx")
    def test_login_refuses_an_option_it_does_not_know(self):
        res = self.resource("demo", {"tests/a_spec.lua": "it('is rich', function() Sim.new():join('Ann'):login({ money = { cash = 5 } }) end)\n"}, "dependency 'es_extended'")
        self.assertIn("Money is cash = 500", run("test", res, code=1)["failures"][0]["message"])


class Rules(Temp):
    def findings(self, folder, *more):
        return {f["rule"] for f in run("check", folder, *more, code=None)["findings"]}

    def test_an_early_return_guards_a_dependency(self):
        guarded = self.resource("a", {"server.lua": "if GetConvar('a:shop', 'off') ~= 'on' then return end\nexports.other_shop:add('a')\n"})
        bare = self.resource("b", {"server.lua": "exports.other_shop:add('a')\n"})
        self.assertNotIn("DEPENDENCY", self.findings(guarded))
        self.assertIn("DEPENDENCY", self.findings(bare))

    def test_assemblies_by_edition(self):
        folder = self.resource("cs", {"Demo.Server.dll": "MZ"}, "server_script 'Demo.Server.dll'")
        self.assertIn("MANIFEST-SCRIPT-TYPE", self.findings(folder))
        self.assertNotIn("MANIFEST-SCRIPT-TYPE", self.findings(folder, "--edition", "enhanced"))


if __name__ == "__main__":
    unittest.main()

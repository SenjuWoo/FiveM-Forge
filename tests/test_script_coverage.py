"""Script scope is separate from executed Lua line coverage."""
import json

from support import Temp, needs, run


@needs("sim")
class ScriptCoverage(Temp):
    def mixed(self, name="mix"):
        return self.resource(name, {
            "server.lua": "Answer = 42",
            "shared.js": "throw Error('not loaded')",
            "client.net.dll": "fixture",
            "other.xyz": "fixture",
            "package.json": '{"scripts":{"test":"node --test"}}',
            "Demo.slnx": "<Solution />",
            "tests/a_spec.lua": f"it('lua', function() expect(Sim.new():eval('{name}', 'return Answer')):is(42) end)",
        }, "shared_script 'shared.js'\nclient_script 'client.net.dll'\nserver_script 'other.xyz'")

    def test_boot_and_parallel_specs(self):
        root = self.mixed()
        self.write("mix/tests/b_spec.lua", "it('second', function() Sim.new() end)")
        boot = run("boot", root, "--players", 2, code=0)
        tested = run("test", root, "--coverage", "--all", code=0)
        self.assertEqual(tested["passed"], 2)
        self.assertEqual(len(tested["tests"]), 2)
        for result in (boot, tested):
            scope = result["script_scope"]
            self.assertEqual(scope["lua_in_plan"], 1)
            self.assertEqual(scope["not_run"], {"JavaScript": 1, "C#": 1, "other": 1})
            shared = next(x for x in scope["files"] if x["file"] == "@mix/shared.js")
            self.assertEqual(set(shared["sides"]), {"client", "server"})
            self.assertIn("npm test", str(scope["checks"]))
            self.assertIn("dotnet test", str(scope["checks"]))
        self.assertEqual(boot["script_scope"]["lua_load_attempts"], 1)
        self.assertNotIn("lua_load_attempts", tested["script_scope"])

    def test_server_targets_and_skips(self):
        self.mixed("resources/first")
        self.write("resources/first/tests/a_spec.lua", "it('first', function() Sim.new() end)")
        self.resource("resources/second", {"server.js": "fixture", "tests/b_spec.lua": "it('second', function() Sim.new() end)"}, "server_script 'server.js'")
        self.resource("resources/idle", {"server.js": "fixture"}, "server_script 'server.js'")
        self.resource("resources/ignored", {"server.js": "fixture"}, "server_script 'server.js'")
        self.write(".fivemforge.json", '{"skip":["ignored"]}')
        self.write("server.cfg", "ensure first\nensure second\n")
        for cmd in ("boot", "test"):
            result = run(cmd, self.dir, "--full", code=0)
            scope = result["script_scope"]
            self.assertEqual(scope["not_run"]["JavaScript"], 2)
            self.assertNotIn("ignored", str(scope))
            self.assertNotIn("idle", str(scope))

    def test_no_lua_and_bounded(self):
        root = self.resource("pure", {f"src/{i}.js": "fixture" for i in range(110)}, "server_script 'src/*.js'")
        d = run("boot", root, code=0)
        self.assertEqual(d["script_scope"]["lua_in_plan"], 0)
        self.assertEqual(d["script_scope"]["not_run"], {"JavaScript": 110})
        self.assertLess(len(json.dumps(d).encode()), 8000)
        self.assertLess(len(d["script_scope"]["files"]), 110)
        self.assertEqual(len(run("boot", root, "--full", code=0)["script_scope"]["files"]), 110)
        self.assertIn("Lua only", run("test", root, code=2)["error"])

    def test_lua_only(self):
        res = self.resource("lua", {"server.lua": "x=1", "tests/a_spec.lua": "it('ok', function() Sim.new() end)"})
        for cmd in ("boot", "test"):
            self.assertNotIn("script_scope", run(cmd, res, code=0))

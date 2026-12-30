"""fivemforge real, and the proof of the simulator: the same questions asked in the genuine FXServer and in the simulator.

The genuine side runs in monitor mode: no licence key, no game server, no player. What a client or a licensed server does is not tested here.
"""
import json
import os
import re
import subprocess
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

from support import FIXTURES, ROOT, Temp, needs, ready, run

from fivemforge import natives, realrun, util
from fivemforge.resources import Resource
from fivemforge.server import artifacts
from fivemforge.server.process import LOOPBACK, Child, argv_for, born, run_until

PARITY = FIXTURES / "parity"
JS_ANSWERS = """(function()
    local text
    repeat Wait(100) text = LoadResourceFile(GetCurrentResourceName(), 'answers.json') until text and text:find('}%s*$')
    return text
end)()"""
CSC = Path(os.environ.get("SystemRoot", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
MANIFEST = "fx_version 'cerulean'\ngame 'gta5'\n"


def answers(log: list[str]) -> dict:
    """{case: result} of the lines `P|case|result`."""
    return dict(x.split("|", 2)[1:] for x in log if x.startswith("P|"))


def genuine(res: Path, seconds: float = 3, **more) -> dict:
    raw = realrun.run(Resource(res), seconds, **more)
    return {**realrun.read(raw, res.name), "raw": raw}


class Reading(unittest.TestCase):
    """The console text of the genuine server, as the forge shows it."""

    def read(self, *lines):
        return realrun.read({"lines": lines, "folder": "C:/x/citizen"}, "shop")

    def test_an_error_with_its_stack(self):
        r = self.read(
            "[      script:monitor] SCRIPT ERROR: @monitor/s.lua:2: attempt to index a nil value (field 'a')",
            "[      script:monitor] > price (@monitor/s.lua:2)",
            "[      script:monitor] > ref (C:/x/citizen//scripting/lua/scheduler.lua:9)",
            "[      script:monitor] > price (@monitor/s.lua:2)",
            "[      script:monitor] next line",
        )
        self.assertIn("in front of `a`", r["errors"][0].pop("fix"), "the advice names the field")
        self.assertEqual(
            r["errors"],
            [
                {
                    "where": "shop@server",
                    "kind": "script",
                    "message": "@shop/s.lua:2: attempt to index a nil value (field 'a')",
                    "trace": "@shop/s.lua:2: in price",
                }
            ],
        )
        self.assertEqual(r["log"][-1], "next line")

    def test_a_failed_export_is_one_line(self):
        head = "[      script:monitor] "
        r = self.read(
            head + "SCRIPT ERROR: @monitor/s.lua:12:",
            head + " An error occurred while calling export `buy` in resource `monitor`:",
            head + "  citizen:/scripting/lua/scheduler.lua:580: SCRIPT ERROR: @monitor/s.lua:2: no money",
            head + "  > buy (@monitor/s.lua:2)",
            head,
            head + " ---",
        )
        self.assertEqual(
            [(e["message"], e["trace"]) for e in r["errors"]],
            [("@shop/s.lua:12: An error occurred while calling export `buy` in resource `shop`: @shop/s.lua:2: no money", "@shop/s.lua:2: in buy")],
        )

    def test_a_print_is_never_an_error(self):
        r = self.read("[      script:monitor] the text SCRIPT ERROR: in the middle", "[      script:monitor] No such export, says my own code",
                      "Error: from console.log", "[    c-scripting-core] script error in native 0000000000000001: caught by pcall")
        self.assertEqual(r["errors"], [])

    def test_javascript(self):
        r = self.read(
            "SCRIPT ERROR in event `shop:buy': Error: boom",
            "> buy (@monitor/s.js:2)",
            "(node:1) UnhandledPromiseRejectionWarning: Error: later",
            "    at buy (@monitor/s.js:8:3)",
            "    at process.runNextTicks (node:internal/x:1:2)",
            "(node:1) [UNDICI-EHPA] Warning: EnvHttpProxyAgent is experimental",
            "    at new EnvHttpProxyAgent (node:internal/deps:1:2)",
        )
        self.assertEqual([(e["message"], e.get("trace")) for e in r["errors"]], [("boom", "@shop/s.js:2: in buy"), ("later", "@shop/s.js:8: in buy")])

    def test_the_end_of_the_server(self):
        r = self.read("Fatal Error: Assertion failure: instance.GetRef()", "[ citizen-server-impl] Error: Assertion failure: instance.GetRef()",
                      "[ citizen-server-impl] File: C:\\gl\\Registry.h, Line: 164")
        self.assertEqual([(e["kind"], e["message"]) for e in r["errors"]], [("crash", "Fatal Error: Assertion failure: instance.GetRef()")])
        self.assertIn("fix", r["errors"][0])


class Wrong(Temp):
    """What the command refuses, before a server starts."""

    def refused(self, *argv, says: str, next: str = ""):
        r = run("real", *argv, code=2)
        self.assertIn(says, r["error"])
        self.assertIn(next, r.get("next", ""))

    def test_input(self):
        shop = self.resource("shop", {"server.lua": "print(1)\n"})
        self.refused(self.dir / "nowhere", says="nowhere")
        self.refused(shop, "--seconds", "0", says="--seconds")
        self.refused(shop, "--set", "price", says="NAME=VALUE")
        if ready("fxserver"):
            self.refused(shop, "--set", 'price="5', says="convar")
        self.refused(self.resource("page", {"client.lua": "print(1)\n"}), says="no server scripts", next="boot")
        self.refused(self.resource("needy", {"server.lua": "print(1)\n"}, "dependency 'ox_lib'"), says="ox_lib", next="boot")
        self.refused(self.dir, says="3 resources")

    def test_a_resource_with_dependencies_learns_why_and_both_ways_on(self):
        needy = self.resource("myserver/resources/needy", {"server.lua": "print(1)\n"}, "dependency 'ox_lib'")
        r = run("real", needy, code=2)
        self.assertIn("ox_lib", r["error"])
        self.assertIn("monitor mode", r["error"])
        self.assertTrue(r["next"].startswith("fivemforge boot"))
        self.assertIn("fivemforge server create <server>", r["ways"]["genuine server"][0])
        self.write("myserver/server.cfg", 'endpoint_add_tcp "127.0.0.1:30120"\n')
        ways = run("real", needy, code=2)["ways"]
        self.assertIn("secrets.cfg", ways["key"])
        self.assertEqual(["live install", "server start", "live restart"], [" ".join(x.split()[1:3]) for x in ways["genuine server"]])
        self.assertIn("myserver", ways["genuine server"][0])
        self.assertIn("needy", ways["genuine server"][-1])

    def test_foreign_code_is_looked_at_first(self):
        bad = "PerformHttpRequest('https://' .. 'example.test/x', function(_, body) assert(load(body))() end)\n"
        self.refused(self.resource("odd", {"server.lua": bad}), says="server.lua:1", next="audit")

    def test_no_network_in_offline_mode(self):
        shop = Resource(self.resource("shop", {"server.lua": "print(1)\n"}))
        with unittest.mock.patch.object(realrun, "offline", lambda: True), self.assertRaisesRegex(util.ForgeError, "offline"):
            realrun.run(shop, network=True)


@needs("fxserver")
class Command(Temp):
    def test_a_resource_runs_and_keeps_its_folder_clean(self):
        shop = self.resource(
            "shop",
            {
                "server.lua": """
            exports('price', function(n) return n * GetConvarInt('shop:tax', 1) end)
            RegisterCommand('stock', function(_, args) print('stock of ' .. args[1])
                SaveResourceFile(GetCurrentResourceName(), 'made.txt', 'x', -1) end, true)
            PerformHttpRequest('http://example.test/x', function(status) print('status ' .. status) end)
        """
            },
        )
        before = sorted(p.name for p in shop.iterdir())
        others = set((util.home() / "tmp").glob("real-*"))  # an interrupted run leaves its folder
        r = run("real", shop, "--seconds", "1", "--set", "shop:tax=3", "--run", "stock water", "--lua", "exports[GetCurrentResourceName()]:price(5)",
                "--lua", "nothing.here", code=1)
        self.assertEqual([x["ok"] for x in r["lua"]], [True, False])
        self.assertEqual(r["lua"][0]["value"], "15")
        self.assertIn("stock of water", r["log"])
        self.assertNotIn("errors", r)
        self.assertEqual(sorted(p.name for p in shop.iterdir()), before)
        self.assertTrue(r["not_checked"])
        self.assertEqual(set((util.home() / "tmp").glob("real-*")) - others, set())

    def test_what_ends_the_server_is_told_and_leaves_no_window(self):
        shop = self.resource("shop", {"server.lua": "CreateThread(function() Wait(0) TriggerClientEvent('x', -1) end)\n"})
        r = run("real", shop, "--seconds", "100", code=1)
        self.assertEqual([e["kind"] for e in r["errors"]], ["crash"])
        self.assertLess(r["seconds"], 90)  # it did not wait for somebody to click a message box away

    def test_a_script_that_never_waits(self):
        shop = self.resource("shop", {"server.lua": "print('up') CreateThread(function() while true do end end)\n"})
        r = run("real", shop, "--seconds", "1", code=1)
        self.assertEqual([e["kind"] for e in r["errors"]], ["hang"])
        self.assertIn("up", r["errors"][0]["trace"])

    def test_compare_with_the_simulator(self):
        shop = self.resource("shop", {"server.lua": "print('same') print(io.stdout and 'genuine' or 'simulator') error('both')\n"})
        r = run("real", shop, "--seconds", "0.5", "--compare", code=1)
        self.assertEqual(r["compare"], {"same_lines": 1, "different": [{"real": ["genuine"], "simulator": ["simulator"]}]})

    @unittest.skipUnless(CSC.is_file(), "the C# compiler of the .NET Framework")
    def test_csharp(self):
        shop = self.resource("shop", {})
        code = self.write(
            "s.cs",
            """using System; using CitizenFX.Core; using System.Threading.Tasks;
            public class S : BaseScript { public S() { Debug.WriteLine("up"); Exports.Add("add", new Func<int, int, int>((a, b) => a + b));
            Tick += Once; }
            async Task Once() { Tick -= Once; await Delay(10); throw new InvalidOperationException("boom"); } }""",
        )
        core = artifacts.require("legacy", None)[1].parent / "citizen/clr2/lib/mono/4.5/CitizenFX.Core.dll"
        done = subprocess.run(
            [str(CSC), "/nologo", "/target:library", f"/out:{shop / 's.net.dll'}", f"/r:{core}", str(code)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stdout)
        (shop / "fxmanifest.lua").write_text(MANIFEST + "server_script 's.net.dll'\n", encoding="utf-8")
        r = run("real", shop, "--seconds", "0.5", "--lua", "exports[GetCurrentResourceName()]:add(2, 3)", code=1)
        self.assertEqual(r["lua"], [{"ok": True, "value": "5"}])
        self.assertIn("boom", r["errors"][0]["message"])


@needs("fxserver")
class OwnDesktop(unittest.TestCase):
    """Programs of the server package start on a desktop of their own, where a message box of theirs is not in the person's way."""

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_environment_exit_code_and_output(self):
        with tempfile.TemporaryDirectory() as td:
            code = "import ctypes, os, sys; u = ctypes.windll.user32; b = ctypes.create_unicode_buffer(99); " \
                   "u.GetUserObjectInformationW(u.GetThreadDesktop(ctypes.windll.kernel32.GetCurrentThreadId()), 2, b, 198, None); " \
                   "print(os.environ['PROOF'], b.value, os.getcwd()); sys.exit(7)"
            r = run_until([os.sys.executable, "-c", code], Path(td), re.compile("never"), 30, env={**os.environ, "PROOF": "grüße"})
            self.assertEqual((r["ended"], r["code"]), ("exit", 7))
            self.assertEqual(r["lines"][0].split()[:2], ["grüße", "fivemforge"])
            self.assertEqual(Path(r["lines"][0].split(" ", 2)[2]).resolve(), Path(td).resolve())

    def test_the_whole_tree_ends(self):
        with tempfile.TemporaryDirectory() as td:
            code = "import subprocess, sys, time; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); " \
                   "print(p.pid, flush=True); time.sleep(60)"
            c = Child([os.sys.executable, "-c", code], Path(td), console=False)
            till = time.time() + 20
            while not c.lines and time.time() < till:
                c.settle()
                time.sleep(0.05)
            inner = int(list(c.lines)[0])
            c.kill()
            self.assertFalse(c.alive())
            time.sleep(0.3)
            self.assertFalse(born(inner))


@needs("sim", "fxserver")
class Parity(unittest.TestCase):
    """Eleven hundred questions to both engines. A difference is fixed in the simulator, or stands in differences.json and in the guide."""

    @classmethod
    def setUpClass(cls):
        cls.real = genuine(PARITY / "lua", 60)
        cls.sim = realrun.simulate(Resource(PARITY / "lua"), 90)
        cls.a, cls.b = answers(cls.real["log"]), answers(cls.sim["log"])
        cls.known = json.loads((PARITY / "differences.json").read_text(encoding="utf-8"))

    def test_the_genuine_server_answered_everything(self):
        self.assertTrue(self.real["done"], self.real["log"][-5:])
        self.assertGreater(len(self.a), 1000)
        self.assertEqual(int(self.a["end"]), len(self.a) - 1 + self.repeated())

    def repeated(self) -> int:
        rows = [x for x in self.real["log"] if x.startswith("P|")]
        return len(rows) - len(self.a)

    def test_only_the_known_differences_are_left(self):
        listed = [c for why, cases in self.known.items() if why != "about" for c in cases]

        def compare(a: dict) -> tuple[dict, list]:
            differ = {k: (a.get(k), self.b.get(k)) for k in a.keys() | self.b.keys() if a.get(k) != self.b.get(k)}
            return {k: v for k, v in differ.items() if k not in listed}, [k for k in listed if k not in differ]
        new, equal = compare(self.a)
        if new or equal:        # a PC that stood still for a moment answers a question about time differently, but not the same one twice
            new2, equal2 = compare(answers(genuine(PARITY / "lua", 60)["log"]))
            new, equal = {k: v for k, v in new.items() if k in new2}, [k for k in equal if k in equal2]
        self.assertEqual(new, {}, "new: genuine first, simulator second")
        self.assertEqual(equal, [], "these are equal now: take them off the list")

    def test_the_guide_names_every_reason(self):
        guide = (ROOT / "src/fivemforge/knowledge/guides/proof.md").read_text(encoding="utf-8").lower()
        self.assertEqual([why for why in self.known if why != "about" and why not in guide], [])

    def test_the_same_errors(self):
        def messages(side):
            return {re.sub(r" \((nil|table)\)$", "", e["message"]) for e in side["errors"] if e["kind"] != "command"}
        self.assertEqual(messages(self.real), messages(self.sim))
        self.assertGreater(len(messages(self.real)), 15)


@needs("fxserver")
class Genuine(unittest.TestCase):
    def test_javascript_answers_as_recorded(self):
        """The simulator runs no JavaScript: the answers of FXServer 38435 are kept, so that a new build shows what changed."""
        r = genuine(PARITY / "js", 4, lua=[JS_ANSWERS])
        self.maxDiff = None
        self.assertEqual(json.loads(r["lua"][0]["value"]), json.loads((PARITY / "js" / "expected.json").read_text(encoding="utf-8")))
        got = {e["message"] for e in r["errors"]}
        texts = ("js event", "js async event", "js export", "js timer", "js tick", "js rejection", "js command")
        self.assertGreater(len([x for x in texts if f"expected: {x}" in got]), 4, got)  # now and then the server's own line cuts one in two

    def test_natives_of_the_other_edition(self):
        """The names the Legacy server lacks are exactly those the forge calls Enhanced only."""
        rows = [r for r in natives.load() if "s" in r["s"]]
        names = sorted({r["l"] for r in rows})
        code = f"""(function() local out = {{}} for _, n in ipairs(json.decode([==[{json.dumps(names)}]==])) do
            if type(_G[n]) ~= 'function' then out[#out + 1] = n end end return out end)()"""
        with tempfile.TemporaryDirectory() as td:
            res = Path(td) / "ask"
            res.mkdir()
            (res / "fxmanifest.lua").write_text(MANIFEST + "server_script 's.lua'\n", encoding="utf-8")
            (res / "s.lua").write_text("", encoding="utf-8")
            r = genuine(res, 0.3, lua=[code])
        self.assertEqual(json.loads(r["lua"][0]["value"]), sorted({r["l"] for r in rows if r.get("e")}))


class Manifest(Temp):
    """The manifest reader of the forge against both genuine loaders."""
    res = PARITY / "manifest"

    def ours(self) -> dict:
        return {k: [e.value for e in v] for k, v in Resource(self.res).manifest.meta.items()}

    @needs("fxserver")
    def test_legacy_reads_the_same(self):
        ours = self.ours()
        keys = sorted(set(ours) | {k[:-1] for k in ours if k.endswith("s")} | {k + "s" for k in ours} | {k + "_extra" for k in ours} | {"p_math"})
        r = genuine(self.res, 0.3, lua=[f"""(function() local out = {{}} for _, k in ipairs(json.decode([==[{json.dumps(keys)}]==])) do
            local n, l = GetNumResourceMetadata('monitor', k), {{}} for i = 1, n do l[i] = GetResourceMetadata('monitor', k, i - 1) end
            if n > 0 then out[k] = l end end return out end)()"""])
        real = json.loads(r["lua"][0]["value"])
        real["server_script"].remove(f"{realrun.BENCH}.lua")
        self.assertEqual(real.pop("p_math"), ["5"])  # computed: the forge says that it does not know
        self.assertEqual(["p_math" in p["message"] for p in Resource(self.res).manifest.problems], [True])

        def objects(t):
            return {k: [json.loads(x) for x in v] if k.endswith("_extra") else v for k, v in t.items() if k not in ("p_extra_text_extra",)}
        own = {k for k in ours if k in ("p_extra", "p_table_extra")}
        self.assertEqual(
            {k: v for k, v in objects({k: v for k, v in real.items() if k not in own}).items()},
            {k: v for k, v in objects({k: v for k, v in ours.items() if k not in own}).items()},
        )
        self.assertEqual([real[k] for k in sorted(own)], [ours[k] for k in sorted(own)])
        order = [x.split("\t")[1] for x in r["log"] if x.startswith("order\t")]
        self.assertEqual(order, [f["rel"] for f in Resource(self.res).script_files("server", repeats=True) if not f.get("missing")])

    @needs("fxserver")
    def test_what_ends_a_legacy_manifest_without_a_word(self):
        for value in ("(true)", " { { 'a' } }"):  # false, nil and a function end it in the same place of the same loader
            with self.subTest(value):
                res = self.dir / "odd"
                res.mkdir(exist_ok=True)
                (res / "s.lua").write_text("print('late')\n", encoding="utf-8")
                (res / "fxmanifest.lua").write_text(f"{MANIFEST}my_option{value}\nserver_script 's.lua'\n", encoding="utf-8")
                r = run("real", res, "--seconds", "0.2", code=1)
                self.assertEqual([(e["where"], e["kind"]) for e in r["errors"]], [("fxmanifest.lua:3", "manifest")])
                self.assertNotIn("log", r)
                self.assertIn("MANIFEST-VALUE", [f["rule"] for f in run("check", res)["findings"]])

    @needs("fxserver-enhanced")
    def test_enhanced_reads_the_same(self):
        """The keyless Enhanced server loads all manifests before it asks for the key. In this copy the function that takes the values raises them."""
        from fivemforge.server.scan import BASE, _skeleton
        exe = artifacts.require("enhanced", None)[1]
        _skeleton(self.res, self.dir / "resources" / "manifest")
        copy = self.dir / "resources" / "manifest" / "fxmanifest.lua"
        copy.write_bytes(b"rawset(_G, 'AddMetaData', function(j) error('@@' .. j, 0) end) " + copy.read_bytes())
        (self.dir / "server.cfg").write_text(BASE, encoding="utf-8")
        r = run_until(argv_for("enhanced", exe, *LOOPBACK), self.dir, re.compile("licen", re.I), 120)
        line = next(x for x in r["lines"] if "@@{" in x)
        real = json.loads(line[line.index("@@{") + 2:])
        self.assertEqual(real.pop("p_math"), 5)

        def text(v):  # this server keeps numbers as numbers
            return {True: "true", False: "false"}.get(v) if isinstance(v, bool) else v if isinstance(v, str) else f"{v:.14g}" + (
                ".0" if isinstance(v, float) and v.is_integer() and abs(v) < 1e15 else "")
        got = {k: [text(x) for x in (v if isinstance(v, list) else [v])] for k, v in real.items()}

        def plain(t):
            return {k: [json.loads(x) for x in v] if k.endswith("_extra") and k not in ("p_extra", "p_table_extra") else v for k, v in t.items()}
        self.assertEqual(plain(got), plain(self.ours()))


if __name__ == "__main__":
    unittest.main()

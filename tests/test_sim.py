"""The offline test engine on our fixtures and on the genuine framework sources."""
import time
import unittest
from unittest import mock

from support import FIXTURES, FRAMEWORKS, Temp, needs, run

from fivemforge import jsflow, simbuild
from fivemforge.util import ForgeError


class Building(unittest.TestCase):
    ABLE = [(["a++"], ["a"], "clang++"), (["b++"], ["b"], "g++")]

    def install(self, *answers):
        with mock.patch.object(simbuild.toolchain, "compilers", lambda: self.ABLE), mock.patch.multiple(simbuild, sources=mock.DEFAULT, _build=mock.DEFAULT) as m:
            m["_build"].side_effect = answers
            return simbuild.install()

    def test_a_compiler_that_cannot_is_passed_over(self):
        """GitHub's Windows machines have a clang that is too old for the headers of their Visual Studio."""
        self.assertEqual({"compiler": "g++"}, self.install(ForgeError("clang++ says no", "STL1000"), {"compiler": "g++"}))

    def test_when_none_can_zig_is_the_way_out(self):
        with self.assertRaises(ForgeError) as e:
            self.install(ForgeError("clang++ says no", "STL1000"), ForgeError("g++ says no"))
        self.assertEqual("fivemforge setup zig sim", e.exception.next)
        self.assertIn("STL1000", e.exception.fix)
        self.assertIn("g++ says no", str(e.exception))


class Patterns(unittest.TestCase):
    def test_a_long_row_of_brackets_does_not_hang_the_reader(self):
        began = time.process_time()
        self.assertIsNone(jsflow.CALL.search("$['x']" + " $['x']" * 60))
        self.assertLess(time.process_time() - began, 1)
        for call in ("a['b'] . c(1)", "a?.b(1)", "a.b(2).c(1)"):
            self.assertTrue(jsflow.CALL.search(call), call)


@needs("sim")
class Engine(Temp):
    def test_shop_specs_and_coverage(self):
        r = run("test", FIXTURES / "shop", "--coverage", code=0)
        self.assertGreaterEqual(r["passed"], 6)
        self.assertTrue(all(c["percent"] == 100 for c in r["coverage"]), r["coverage"])

    def test_a_script_error_fails_the_run(self):
        res = self.resource("broken", {"server.lua": "CreateThread(function() Wait(10) local t = nil print(t.x) end)\n"})
        r = run("boot", res, "--players", 0, code=1)
        self.assertIn("attempt to index a nil value", r["errors"][0]["message"])
        self.assertIn("server.lua:1", r["errors"][0]["message"])

    def test_export_results_keep_fivem_rules(self):
        a = self.resource("provider", {"server.lua": "exports('hole', function() return nil, 'reason' end)\nexports('pair', function() return false, 'reason' end)\n"})
        self.resource("caller", {"server.lua": "CreateThread(function() print('hole', select('#', exports.provider:hole())) print('pair', exports.provider:pair()) end)\n"},
                      "dependency 'provider'")
        r = run("boot", a.parent, "--players", 0, code=0)
        text = "\n".join(x if isinstance(x, str) else x.get("text", str(x)) for x in r["log"])
        self.assertIn("pair\tfalse\treason", text.replace("    ", "\t"))
        self.assertNotIn("hole\t2", text)


@needs("sim", "libs")
class Database(unittest.TestCase):
    def test_bank_on_oxmysql_and_ox_lib(self):
        self.assertGreaterEqual(run("test", FIXTURES / "bank", code=0)["passed"], 9)


class Frameworks(unittest.TestCase):
    """Real sources, players joining, no error allowed."""

    def boot(self, framework, path):
        r = run("boot", FRAMEWORKS / framework / path, "--framework", framework, "--players", 2, "--seconds", 3, code=0)
        self.assertNotIn("dependencies_not_found", r)
        refused = [w for w in r.get("warnings", []) if "was refused" in str(w)]
        self.assertFalse(refused)

    @needs("sim", "libs", "esx")
    def test_esx(self):
        self.boot("esx", "esx_core/[core]/es_extended")

    @needs("sim", "libs", "qbcore")
    def test_qbcore(self):
        self.boot("qbcore", "qb-core")

    @needs("sim", "libs", "qbox")
    def test_qbox(self):
        self.boot("qbox", "qbx_core")


if __name__ == "__main__":
    unittest.main()

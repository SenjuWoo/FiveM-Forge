"""The offline test engine on our fixtures and on the genuine framework sources."""
import unittest

from support import FIXTURES, FRAMEWORKS, Temp, needs, run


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

"""The kept result of a check: as good as a new one, and never older than the files."""
import os
import unittest
from unittest import mock

from support import Temp, run

from fivemforge import lint, verdict
from fivemforge.lint import kept


class Kept(Temp):
    def setUp(self):
        super().setUp()
        self.shop = self.resource("server/resources/shop", {"server.lua": "RegisterNetEvent('shop:buy', function(n)\n    print('x')\nend)\nprnt('typo')\n"})
        self.write("server/server.cfg", "ensure shop\n")
        for patch in (mock.patch.object(kept, "WORTH", 0), mock.patch.object(kept, "home", lambda: self.dir / "home")):
            patch.start()
            self.addCleanup(patch.stop)

    def look(self) -> tuple[list, bool]:
        """(findings, whether the rules ran)"""
        with mock.patch.object(lint, "_run", wraps=lint._run) as ran:
            rows = verdict.Look(str(self.shop)).run()
        return rows, bool(ran.call_count)

    def test_the_same_files_are_read_once(self):
        first, ran = self.look()
        self.assertTrue(ran and first)
        self.assertEqual((first, False), self.look())

    def test_every_change_counts(self):
        def script():
            self.write("server/resources/shop/server.lua", "print('typo')\n")

        def same_size_and_later():
            path = self.shop / "server.lua"
            path.write_text(path.read_text(encoding="utf-8").replace("'typo'", "'tipo'"), encoding="utf-8")
            os.utime(path, ns=(1, 1))
        changes = {
            "a script": script, "the same size": same_size_and_later, "a new file": lambda: self.write("server/resources/shop/web/new.html", "<p>"),
            "a file less": lambda: [(self.shop / x).unlink() for x in ("web/new.html", "fxmanifest.lua")] and self.write("server/resources/shop/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nserver_script 'server.lua'\n"),
            "the settings of the server": lambda: self.write("server/server.cfg", "ensure shop\nensure bank\n"),
            "an ignore": lambda: self.write("server/resources/shop/.fivemforge.json", '{"ignore": ["*"]}'),
        }
        self.look()
        for what, change in changes.items():
            with self.subTest(what):
                change()
                self.assertTrue(self.look()[1])
                self.assertFalse(self.look()[1])
        self.assertEqual([], self.look()[0], "everything is ignored now")

    def test_a_broken_or_forbidden_cache_is_no_problem(self):
        first, _ = self.look()
        for path in (self.dir / "home/cache/lint").glob("*.json"):
            path.write_text("{", encoding="utf-8")
        self.assertEqual((first, True), self.look())
        with mock.patch.object(kept, "write_text", side_effect=PermissionError("no")):
            self.write("server/server.cfg", "ensure bank\n")
            self.assertTrue(self.look()[1])

    def test_only_the_newest_stay(self):
        def write(path, text, real=kept.write_text):  # a clock with coarse steps gives all of them one time
            real(path, text)
            os.utime(path, (1, 1))

        with mock.patch.object(kept, "KEEP", 2), mock.patch.object(kept, "write_text", side_effect=write):
            for i in range(4):
                kept.store(str(i), {"n": i})
                self.assertEqual({"n": i}, kept.recall(str(i)), "what was just written stays")
        self.assertEqual(2, len(list((self.dir / "home/cache/lint").glob("*.json"))))

    def test_the_oldest_goes_first(self):
        with mock.patch.object(kept, "KEEP", 2):
            for i in range(4):
                kept.store(str(i), {"n": i})
                newest = max((self.dir / "home/cache/lint").glob("*.json"), key=lambda p: p.stat().st_mtime_ns)
                os.utime(newest, (i + 1, i + 1))
        self.assertEqual([None, None, {"n": 2}, {"n": 3}], [kept.recall(str(i)) for i in range(4)])


class OneRun(Temp):
    def test_check_optimize_and_audit_agree(self):
        res = self.resource("till", {"server.lua": "RegisterNetEvent('till:pay', function(amount)\n    local xPlayer = exports.es_extended:getSharedObject().GetPlayerFromId(source)\n    xPlayer.addMoney(amount)\nend)\n"},
                            "dependency 'es_extended'")
        rules = {f["rule"] for f in run("check", res, "--full", code=1)["findings"] if f["why"] == "exploit"}
        self.assertIn("CLIENT-AMOUNT", rules)
        self.assertIn("CLIENT-AMOUNT", {o["rule"] for o in run("audit", res, code=None)["open_events"]["worst"]})


if __name__ == "__main__":
    unittest.main()

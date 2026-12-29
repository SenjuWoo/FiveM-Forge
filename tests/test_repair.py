"""Repairs: every edit a rule hands over fits, removes its finding and brings no new error; files keep their line ends; nothing is lost."""
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import bench
import test_lint
from support import Temp, run

from fivemforge import lint, repair, util
from fivemforge.lint import rank
from fivemforge.repair import Session
from fivemforge.verdict import Look

STAYS = {"GONE", "MANIFEST-STALE", "MANIFEST-VERSION", "NUI-ANSWER"}  # the same file holds a second case that somebody has to decide


class Edits(unittest.TestCase):
    """The planted bugs of the benchmark and the bad cases of the rules, repaired one and all."""

    def repair(self, root: Path, edition: str, name: str) -> list[dict]:
        look = Look(str(root), edition)
        rows = look.run()
        self.assertEqual([], [(f["rule"], f["resource"], f["message"]) for f in rows if f.get("edit") and not look.edit(f)], f"{name}: an edit that does not fit")
        done = Session(look.folders, look.run, look.known)
        left = done.run(rows, lambda f: look.edit(f) is not None)
        self.assertEqual([], [(f["rule"], f["message"], f["because"]["message"]) for f in done.taken_back], f"{name}: an edit that breaks something")
        gone = {(f["rule"], f["resource"], f["file"]) for f in done.applied}
        self.assertEqual([], [(f["rule"], f["message"]) for f in left if (f["rule"], f["resource"], f["file"]) in gone and f["rule"] not in STAYS],
                         f"{name}: repaired and still there")
        return done.applied

    def test_the_benchmark(self):
        folder = Path(tempfile.mkdtemp(prefix="forge-repair-"))
        self.addCleanup(shutil.rmtree, folder, True)
        for case in bench.cases():
            if case.planted:
                case.build(folder / "resources", True)
        done = self.repair(folder / "resources", "legacy", "benchmark")
        self.assertGreaterEqual(len(done), 70)
        self.assertGreaterEqual(len({f["rule"] for f in done}), 40)

    def test_the_cases_of_the_rules(self):
        maker = test_lint.Rules("test_every_case")
        maker.setUp()
        self.addCleanup(maker.doCleanups)
        seen = set()
        for i, (rule, kind, edition, files, where) in enumerate(test_lint.cases()):
            if kind == "bad" and rule not in seen:
                seen.add(rule)
                self.repair(maker.build(i, files)[0], edition, where)


class Files(Temp):
    def shop(self, name="shop", **files):
        text = {"server.lua": "RegisterNetEvent('shop:buy', function(item)\n    Wait(10)\n    print(source, item)\nend)\n"}
        return self.resource(name, {**text, **{k.replace("_", "."): v for k, v in files.items()}})

    def test_line_ends_mark_and_character_set_stay(self):
        for name, raw in {"crlf": b"\xef\xbb\xbfa\r\nb\r\nc", "mixed": b"a\r\nb\nc\nd\n", "ansi": "a\nb\nc \xe4\n".encode("cp1252")}.items():
            path = self.dir / f"{name}.lua"
            path.write_bytes(raw)
            repair.write(path, util.read_text(path).replace("b", "B\nnew"))
            self.assertEqual(path.read_bytes(), raw.replace(b"b", b"B\r\nnew" if name == "crlf" else b"B\nnew"))

    def test_apply_and_undo(self):
        res = self.shop()
        old = (res / "server.lua").read_bytes()
        seen = run("check", res, code=1)
        first = seen["findings"][0]
        self.assertEqual((first["rule"], first["safe"], first["why"]), ("SOURCE-LATE", True, "breaks"))
        self.assertIn("--apply", seen["next"])
        lines = (res / "server.lua").read_text().split("\n")
        for op in first["edit"]["ops"]:
            self.assertEqual("\n".join(lines[op["line"] - 1:][:op["old"].count("\n") + 1]), op["old"])
        dry = run("check", res, "--apply", "--dry")
        self.assertFalse(dry["written"])
        self.assertEqual((res / "server.lua").read_bytes(), old)
        done = run("check", res, "--apply")
        self.assertIn("local src = source", (res / "server.lua").read_text())
        self.assertGreaterEqual(done["applied"], 1)
        self.assertIn("server.lua", run("check", res, "--undo")["brought_back"])
        self.assertEqual((res / "server.lua").read_bytes(), old)
        self.assertIn("no repair", run("check", res, "--undo", code=2)["error"])

    def test_undo_leaves_what_was_changed_since(self):
        res = self.shop()
        run("check", res, "--apply")
        (res / "server.lua").write_text("print('mine')\n")
        self.assertIn("server.lua", run("check", res, "--undo", code=1)["changed_since"])
        self.assertEqual((res / "server.lua").read_text(), "print('mine')\n")
        run("check", res, "--undo", "--force")
        self.assertIn("source", (res / "server.lua").read_text())

    def test_next_gives_one_until_nothing_is_left(self):
        res = self.shop(client_lua="RegisterCommand('x', function()\n    print(GetEntityCoord(PlayerPedId()))\nend, false)\n")
        for _ in range(9):
            out, _ = run("check", res, "--next", code=None), 0
            if out["done"]:
                break
            finding = out["finding"]
            self.assertTrue(out["next"].endswith(f"--apply {finding['id']}"), out)
            run("check", res, "--apply", finding["id"], code=None)
        self.assertTrue(out["done"])
        self.assertIn("GetEntityCoords", (res / "client.lua").read_text())

    def test_what_is_right_can_be_said_in_the_language_of_the_file(self):
        page = {"client.lua": "RegisterNUICallback('close', function(_, cb) SetNuiFocus(false, false) cb({}) end)\nRegisterCommand('t', function() SetNuiFocus(true, true) end)\n",
                "app.js": "onkeyup = (e) => {\n  if (e.key === 'Escape') fetch(`https://${GetParentResourceName()}/clsoe`, { method: 'POST', body: '{}' });\n};\n",
                "index.html": "<!doctype html><script src='app.js'></script>"}
        tablet = self.resource("tablet", page, "ui_page 'index.html'\nfiles { 'index.html', 'app.js' }")
        first = run("check", tablet, "--next", code=None)
        self.assertEqual("NUI-NAME", first["finding"]["rule"])
        self.assertIn("then put  // forge: ignore NUI-NAME  on the line above it", first["not_a_mistake"])
        text = (tablet / "app.js").read_text(encoding="utf-8")
        (tablet / "app.js").write_text(text.replace("  if", "  // forge: ignore NUI-NAME\n  if"), encoding="utf-8")
        self.assertNotIn("NUI-NAME", str(run("check", tablet, code=None)["findings"]))

    def test_wrong_calls_say_what_to_do(self):
        res = self.shop()
        self.assertIn("--next", run("check", res, "--apply", "ffffff", code=2)["next"])
        (res / "server.lua").write_text("RegisterNetEvent('shop:tow', function(net)\n    DeleteEntity(NetworkGetEntityFromNetworkId(net))\nend)\n")
        row = next(f for f in run("check", res, code=1)["findings"] if f["rule"] == "CLIENT-TARGET")
        self.assertNotIn("edit", row)
        self.assertIn("no exact edit", run("check", res, "--apply", row["id"], code=2)["error"])

    def test_code_of_others_is_left_alone(self):
        res = self.shop("qb-core")
        self.assertEqual(run("check", res, "--apply", code=1)["applied"], 0)
        row = run("check", res, code=1)["findings"][0]
        self.assertIn("--third-party", run("check", res, "--apply", row["id"], code=2)["next"])
        self.assertEqual(run("check", res, "--apply", row["id"], "--third-party")["applied"], 1)

    def test_an_edit_that_breaks_something_goes_out_again(self):
        res = self.resource("half", {"server.lua": "local a = 1\nlocal b = 2\nprint(a, b)\n"})
        look = Look(str(res))
        rows = [{"id": x, "rule": "X", "level": "warning", "resource": "half", "file": "server.lua", "line": n, "message": x, "edit": [repair.on_line("server.lua", n, *swap)]}
                for x, n, swap in (("good", 1, ("1", "10")), ("bad", 2, ("local b = 2", "Missing()")), ("fine", 3, ("print(a, b)", "print(b, a)")))]

        def examine():
            text = (res / "server.lua").read_text().split("\n")
            left = [r for r in rows if text[r["line"] - 1].endswith(r["edit"][0]["old"])]
            return left + [{"id": "new", "rule": "Y", "level": "error", "resource": "half", "file": "server.lua", "line": 2, "message": "boom"}] * ("Missing" in text[1])
        done = Session(look.folders, examine, lambda res, rel: lambda name: True)
        done.run(rows, lambda f: True)
        self.assertEqual(([f["id"] for f in done.applied], [f["id"] for f in done.taken_back]), (["good", "fine"], ["bad"]))
        self.assertEqual((res / "server.lua").read_text(), "local a = 10\nlocal b = 2\nprint(b, a)\n")

    def test_a_repair_that_is_cut_off_can_be_taken_back(self):
        res = self.resource("cut", {"server.lua": "local a = 1\nprint(a)\n"})
        look, old = Look(str(res)), (res / "server.lua").read_bytes()
        row = {"id": "x", "rule": "X", "level": "warning", "resource": "cut", "file": "server.lua", "line": 1, "message": "m", "edit": [repair.on_line("server.lua", 1, "1", "2")]}

        def stop():
            self.assertNotEqual(old, (res / "server.lua").read_bytes())
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            Session(look.folders, stop, lambda *_: lambda name: True, repair.Undo(look.root)).run([row], lambda f: True)
        self.assertEqual(old, (res / "server.lua").read_bytes())
        self.assertEqual([], repair.Undo(look.root).times())
        repair.Undo(look.root).before(res / "server.lua", old)  # the PC went off before the end
        (res / "server.lua").write_text("half")
        self.assertEqual(["server.lua"], run("check", res, "--undo", code=0)["brought_back"])
        self.assertEqual(old, (res / "server.lua").read_bytes())

    @unittest.skipUnless(os.name == "nt", "a junction is the link everybody may make on Windows")
    def test_a_resource_that_is_a_link(self):
        import _winapi
        real = self.resource("linked", {"server.lua": "RegisterNetEvent('linked:a', function()\n    Wait(100)\n    print(source)\nend)\n"})
        (self.dir / "srv" / "resources").mkdir(parents=True)
        _winapi.CreateJunction(str(real), str(self.dir / "srv" / "resources" / "linked"))
        self.addCleanup(os.rmdir, self.dir / "srv" / "resources" / "linked")
        old = (real / "server.lua").read_bytes()
        self.assertGreater(run("check", self.dir / "srv" / "resources", "--apply", code=None)["applied"], 0)
        self.assertIn(b"local src = source", (real / "server.lua").read_bytes())
        run("check", self.dir / "srv" / "resources", "--undo", code=0)
        self.assertEqual(old, (real / "server.lua").read_bytes())


CRATE = """local ESX = exports.es_extended:getSharedObject()

-- the crate at the harbour
RegisterNetEvent('till:crate', function()
    local src = source
    if #(GetEntityCoords(GetPlayerPed(src)) - vec3(1.0, 2.0, 3.0)) < 5.0 then
        ESX.GetPlayerFromId(src).addInventoryItem('water', 1)
    end
end)

RegisterNetEvent('till:wage', function()
    ESX.GetPlayerFromId(source).addMoney(500)
end)

RegisterNetEvent('till:crates', function()
    for i = 1, 3 do
        ESX.GetPlayerFromId(source).addInventoryItem('water', i)
    end
end)

ESX.RegisterServerCallback('till:pears', function(source, cb, data)
    cb(ESX.GetPlayerFromId(source).addInventoryItem('pear', data.count))
end)
"""


class Decisions(Temp):
    """What nobody can know, like how many or how often, is offered as edits to pick from."""

    def setUp(self):
        super().setUp()
        self.till = self.resource("till", {"server.lua": CRATE}, "dependency 'es_extended'")

    def text(self) -> str:
        return (self.till / "server.lua").read_text(encoding="utf-8")

    def test_the_first_way_repairs_everything(self):
        for _ in range(4):  # a payout with a limit on how many still needs one on how often
            open_ = [f["id"] + ":1" for f in run("check", self.till, code=None)["findings"] if f.get("choose")]
            if not open_:
                break
            done = run("check", self.till, "--apply", *open_, code=None)
            self.assertEqual((len(open_), None), (done["applied"], done.get("taken_back")))
        left = run("check", self.till, code=0)["findings"]
        self.assertEqual([], [f["message"] for f in left if f["why"] == "exploit"])
        text = re.sub(r"last(Time|Payout)\d*", "last", self.text())
        self.assertIn("""    if #(GetEntityCoords(GetPlayerPed(src)) - vec3(1.0, 2.0, 3.0)) < 5.0 then
        if os.time() - (last[src] or 0) < 10 then return end
        last[src] = os.time()
        ESX""", text)
        self.assertIn("local last = {}\n-- the crate at the harbour\n", text)
        self.assertIn("then return end\n    last[source] = os.time()\n    for i = 1, 3 do", text, "a pause inside the loop would eat the second round")
        self.assertIn("if type(data) ~= 'table' or math.type(data.count) ~= 'integer' or data.count < 1 or data.count > 10 then return cb(false) end", text)

    def test_another_way_and_wrong_ways(self):
        f = next(f for f in run("check", self.till, code=1)["findings"] if f["at"] == "server.lua:12")
        self.assertIn("once every minute", f["choose"][f["id"] + ":2"])
        for wrong in (f["id"], f["id"] + ":9", f["id"] + ":x"):
            r = run("check", self.till, "--apply", wrong, code=2)
            self.assertIn(":2 = once every minute", r["fix"])
            self.assertTrue(r["next"].endswith(f["id"] + ":1"))
        self.assertEqual(CRATE, self.text())
        self.assertIn("< 60 then", str(run("check", self.till, "--apply", f["id"] + ":2", "--dry", code=0)["edits"]))
        run("check", self.till, "--apply", f["id"] + ":4", code=None)
        self.assertIn("if lastTime[source] then return end\n    lastTime[source] = true", self.text())
        run("check", self.till, "--undo", code=0)
        self.assertEqual(CRATE, self.text())


class FromCode(Temp):
    def test_every_option_has_a_value_for_callers_that_do_not_know_it(self):
        from fivemforge.commands import checking
        from fivemforge.registry import COMMANDS
        names = {(x.names[0].lstrip("-") if x.names[0].startswith("-") else x.names[0]).replace("-", "_") for x in COMMANDS["check"].args}
        self.assertEqual(names, set(checking.LEFT_OUT))
        self.assertTrue(checking.check(checking.Namespace(path=str(self.resource("shop", {"server.lua": "print('open')\n"}))))["ok"])


class Order(unittest.TestCase):
    def test_every_name_in_the_ranking_is_a_rule(self):
        lint.load()
        for name in {*rank.STOPS, *rank.EXPLOIT, *rank.SLOW, *rank.MEDIUM, *rank.NOT}:
            self.assertTrue([r for r in lint.RULES if rank._in(r, [name])], name)

    def test_words(self):
        rows = [{"rule": r, "level": lv, "resource": "a", "file": "", "line": 1} for r, lv in (("PLATE-BLANKS", "info"), ("CLIENT-NAN", "error"), ("SYNTAX", "error"), ("GONE", "error"))]
        self.assertEqual([f["rule"] for f in rank.judge(rows)], ["SYNTAX", "GONE", "CLIENT-NAN", "PLATE-BLANKS"])
        self.assertEqual(rank.in_words(rows), "2 things stop it from working, 1 can be exploited, 1 is polish")

    def test_one_slip_of_the_finger(self):
        for a, b, same in (("PlayerPedID", "PlayerPedId", True), ("RemoveMony", "RemoveMoney", True), ("balnce", "balance", True), ("reciept", "receipt", True),
                           ("GetNetworkTimer", "GetNetworkTime", True), ("door_opened", "door_open", False), ("buy", "bus", False)):
            self.assertEqual(repair.close(a, b), same, (a, b))


if __name__ == "__main__":
    unittest.main()

"""compare: what a new version lost against the old one."""
import json
import subprocess

from support import Temp, needs, repository, run

OLD = {
    "shared.lua": "Config = { Price = 40, Distance = 2.0, Places = { a = vector3(1.0, 2.0, 3.0) } }\n",
    "server.lua": "lib = nil\nRegisterNetEvent('shop:buy', function() end)\nAddEventHandler('shop:paid', function() end)\n"
                  "exports('Stock', function() return 3 end)\nRegisterCommand('restock', function() end, true)\n",
    "client.lua": "RegisterCommand('+shop', function() TriggerServerEvent('shop:buy') end, false)\nRegisterCommand('-shop', function() end, false)\n"
                  "RegisterKeyMapping('+shop', 'Shop', 'keyboard', 'E')\nRegisterNUICallback('close', function(_, cb) cb({}) end)\n"
                  "SetResourceKvp('shop:last', 'x')\nlocal b = AddBlipForCoord(10.0, 20.0, 30.0)\nSetBlipSprite(b, 52)\n",
}


@needs("sim")
class Compare(Temp):
    def both(self, new: dict[str, str], old: dict[str, str] | None = None, *more, code: int | None = None) -> dict:
        was = self.resource("old/shop", old or OLD)
        now = self.resource("new/shop", {**(old or OLD), **new})
        return run("compare", now, "--old", was, *more, code=code)

    def test_the_same_files_lose_nothing(self):
        r = self.both({}, code=0)
        self.assertTrue(r["ok"], r)
        self.assertNotIn("gone", r)

    def test_what_is_gone_is_named_by_its_kind(self):
        r = self.both({"client.lua": "TriggerServerEvent('shop:buy')\n"}, code=1)
        gone = {k: [x["name"] for x in v] for k, v in r["gone"].items()}
        self.assertEqual(["/+shop", "/-shop"], sorted(gone["command"]))
        self.assertEqual(["+shop"], gone["key"])
        self.assertEqual(["close"], gone["page callback"])
        self.assertEqual(["shop:last"], gone["saved name"])
        self.assertEqual(["sprite 52 at 10, 20"], gone["blip"])
        self.assertNotIn("event", gone)

    def test_what_is_gone_and_still_used_comes_first(self):
        r = self.both({"server.lua": OLD["server.lua"].replace("'shop:buy'", "'shop:buyItem'")}, code=1)
        row = r["first"]["rows"][0]
        self.assertEqual(("event", "shop:buy", "shop:buyItem"), (row["kind"], row["name"], row["perhaps_now"]))
        self.assertEqual(["shop/client.lua:1"], row["still_used"])

    def test_a_variable_of_the_same_name_is_no_call(self):
        client = OLD["client.lua"].replace("RegisterNUICallback('close', function(_, cb) cb({}) end)", "local close = 'close'")
        r = self.both({"client.lua": client, "page.js": "const close = 1"}, code=1)
        self.assertNotIn("first", r)
        self.write("new/shop/page.js", "fetch('https://shop/close')")
        r = run("compare", self.dir / "new/shop", "--old", self.dir / "old/shop", code=1)
        self.assertEqual(["shop/page.js:1"], r["first"]["rows"][0]["still_used"])

    def test_an_export_that_is_still_called(self):
        r = self.both({"server.lua": OLD["server.lua"].replace("exports('Stock', function() return 3 end)", "CreateThread(function() if Later then exports.shop:Stock() end end)")}, code=1)
        self.assertEqual("Stock", r["first"]["rows"][0]["name"])

    def test_a_comment_does_not_use_a_name(self):
        r = self.both({"server.lua": OLD["server.lua"].replace("AddEventHandler('shop:paid', function() end)", "-- shop:paid is gone")}, code=1)
        self.assertNotIn("first", r)
        self.assertEqual("shop:paid", r["gone"]["event"][0]["name"])

    def test_settings_that_are_gone_or_changed(self):
        r = self.both({"shared.lua": "Config = { Price = 99, Places = { a = vector3(1.0, 2.0, 3.0) } }\n"}, code=1)
        self.assertEqual([("Config.Distance", 2)], [(x["name"], x["was"]) for x in r["gone"]["setting"]])
        self.assertEqual([("Config.Price", 40, 99)], [(x["name"], x["was"], x["is"]) for x in r["changed_settings"]])

    def test_another_value_alone_is_no_loss(self):
        r = self.both({"shared.lua": OLD["shared.lua"].replace("40", "45")}, code=0)
        self.assertEqual(1, len(r["changed_settings"]))

    def test_chance_and_time_do_not_count(self):
        dice = {**OLD, "shared.lua": OLD["shared.lua"] + "Plate = { text = tostring(math.random(10 ^ 8)) }\nSeen = {}\n"
                "CreateThread(function() while true do Wait(1000) Seen[#Seen + 1] = GetGameTimer() end end)\n"}
        self.assertTrue(self.both({}, dice, code=0)["ok"])

    def test_a_new_error_is_a_loss(self):
        r = self.both({"server.lua": OLD["server.lua"] + "error('no stock table')\n"}, code=1)
        self.assertIn("no stock table", " ".join(r["new_errors"]))

    def test_tables_and_columns(self):
        old = self.resource("old/shop", OLD)
        new = self.resource("new/shop", OLD)
        self.write("old/shop/shop.sql", "CREATE TABLE shop_stock (id INT, item VARCHAR(20), amount INT);\nCREATE TABLE shop_log (id INT);\n")
        self.write("new/shop/shop.sql", "CREATE TABLE shop_stock (id INT, item VARCHAR(20));\n")
        gone = run("compare", new, "--old", old, code=1)["gone"]
        self.assertEqual(["shop_log"], [x["name"] for x in gone["table"]])
        self.assertEqual(["shop_stock.amount"], [x["name"] for x in gone["column"]])

    def test_a_table_that_the_script_creates(self):
        without = "MySQL = { query = function() end }\n" + OLD["server.lua"]
        old = {**OLD, "server.lua": without + "MySQL.query([[CREATE TABLE IF NOT EXISTS `shop_debts` (`id` INT, `owner` VARCHAR(60))]])\n"}
        self.assertTrue(self.both({}, old, code=0)["ok"])
        r = self.both({"server.lua": without}, old, code=1)
        self.assertEqual({"table": ["shop_debts"]}, {k: [x["name"] for x in v] for k, v in r["gone"].items()})

    def test_what_is_meant_is_written_down(self):
        self.write("new/shop/.fivemforge.json", json.dumps({"compare": {"meant": {"command /restock": "now in /admin"}}}))
        r = self.both({"server.lua": OLD["server.lua"].replace("RegisterCommand('restock', function() end, true)\n", "")}, code=0)
        self.assertEqual(1, r["meant"])

    def test_another_folder_name_is_no_difference(self):
        files = {"server.lua": "RegisterNetEvent(GetCurrentResourceName() .. ':buy', function() end)\nRegisterNetEvent('shop_old:sell', function() end)\n"}
        old, new = self.resource("a/shop_old", files), self.resource("b/shop", files)
        self.assertTrue(run("compare", new, "--old", old, code=0)["ok"])

    def test_a_whole_resource_that_is_gone(self):
        for side in ("old", "new"):
            self.resource(f"{side}/resources/shop", OLD)
        self.resource("old/resources/bank", {"shared.lua": "Bank = { fee = 3 }\n", "server.lua": "RegisterCommand('fees', function() end, true)\n"})
        r = run("compare", self.dir / "new/resources", "--old", self.dir / "old/resources", code=1)
        self.assertEqual({"resource": ["bank"], "command": ["/fees"]}, {k: [x["name"] for x in v] for k, v in r["gone"].items()})

    def test_half_a_look_is_not_called_fine(self):
        files = {**OLD, "server.lua": "lib.callback.register('shop:open', function() end)\n" + OLD["server.lua"].replace("lib = nil\n", "")}
        old, new = (self.resource(f"{x}/shop", files, "dependency 'no_such_library'") for x in ("old", "new"))
        r = run("compare", new, "--old", old, code=1)
        self.assertIn("compared only in part, because shop broke off", r["says"][:60])
        self.assertEqual(["no_such_library"], r["dependencies_not_found"])
        self.assertIn("--lib", r["next"])

    def test_a_missing_library_that_nothing_needs_at_the_start(self):
        old, new = (self.resource(f"{x}/shop", OLD, "dependency 'no_such_library'") for x in ("old", "new"))
        self.assertTrue(run("compare", new, "--old", old, code=0)["ok"])

    def test_an_earlier_commit(self):
        repo = self.dir / "work"
        shop = self.resource("work/[local]/shop", OLD)
        repository(repo)
        for argv in (["add", "."], ["commit", "-qm", "first"]):
            subprocess.run(["git", "-C", str(repo), *argv], check=True, capture_output=True)
        (shop / "server.lua").write_text(OLD["server.lua"].replace("exports('Stock', function() return 3 end)\n", ""), encoding="utf-8")
        r = run("compare", shop, "--old", "HEAD", code=1)
        self.assertEqual(["Stock"], [x["name"] for x in r["gone"]["export"]])

    def test_a_wrong_question_says_how_to_ask(self):
        shop = self.resource("shop", OLD)
        self.assertIn("--old", run("compare", shop, code=2)["fix"])
        self.assertIn("same folder", run("compare", shop, "--old", shop, code=2)["error"])
        self.assertIn("--old", run("compare", shop, "--old", "no-such-thing", code=2)["fix"])

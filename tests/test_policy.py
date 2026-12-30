"""check --policy: what the rules of the platform say about a server, as advice with clause, date and link."""
import unittest

from support import Temp, run

from fivemforge import policy

CASE = """
RegisterNetEvent('cases:open', function(name)
    local src = source
    exports.ox_inventory:RemoveItem(src, 'loot_box', 1)
    local win = Config.Prizes[math.random(#Config.Prizes)]
    exports.ox_inventory:AddItem(src, win, 1)
end)
"""
STORE = """
RegisterCommand('tebex_delivery', function(source, args)
    if source ~= 0 then return end
    local player = exports.qbx_core:GetPlayer(tonumber(args[1]))
    player.Functions.AddMoney('bank', tonumber(args[2]))
end, true)
"""
CARS = """
return {
    { model = 'sultan', name = 'Sultan', brand = 'Karin', price = 12000 },
    { model = 'm4x', name = 'M4 Competition', brand = 'BMW', price = 90000 },
}
"""


class Policy(Temp):
    def look(self, *more):
        return run("check", self.dir, "--policy", "--full", *more, code=0)

    def kinds(self, got) -> dict:
        return {(f["rule"], f["at"].split(":")[0] if "at" in f else ""): f for f in got["findings"]}

    def test_a_server_that_touches_many_rules(self):
        self.write("server.cfg", 'sv_projectName "^1GTA Night City"\nsets tags "a,b,c,d,e,f"\nensure cases\n')
        self.resource("resources/cases", {"server.lua": CASE}, "server_script 'server.lua'\n")
        self.resource("resources/orders", {"server.lua": STORE}, "server_script 'server.lua'\n")
        self.resource("resources/shop", {"shared/vehicles.lua": CARS, "web/index.html": "<p>Buy 500k ingame cash for 5 Euro at paypal.me/somebody</p>"},
                      "shared_script 'shared/vehicles.lua'\nui_page 'web/index.html'\nfile 'web/index.html'\n")
        songs = self.resource("resources/radio", {"client.lua": "local a = 'https://www.youtube.com/watch?v=abc'"}, "client_script 'client.lua'\n")
        (songs / "song.mp3").write_bytes(b"ID3\x03\0\0\0\0\0\0TPE1\0\0\0\x09\0\0\x00A Singer" + b"TIT2\0\0\0\x07\0\0\x00A Song" + bytes(50))
        (songs / "stream").mkdir()
        (songs / "stream/bmwm5.yft").write_bytes(b"RSC7")
        (songs / "stream/s_m_y_cop_01_white_full_01.awc").write_bytes(b"ADAT")
        got = self.look()
        found = self.kinds(got)
        for rule, at, sure in (("chance", "cases/server.lua", "likely"), ("currency", "orders/server.lua", "likely"), ("currency", "shop/web/index.html", "likely"),
                               ("shop", "shop/web/index.html", "look"), ("brands", "shop/shared/vehicles.lua", "likely"), ("brands", "radio/stream/bmwm5.yft", "likely"),
                               ("music", "radio/song.mp3", "likely"), ("music", "radio/client.lua", "look"),
                               ("voices", "radio/stream/s_m_y_cop_01_white_full_01.awc", "likely"), ("name", "server.cfg", "likely"), ("listing", "server.cfg", "likely"),
                               ("notice", "", "look")):
            self.assertIn((rule, at), found, rule)
            self.assertEqual(sure, found[rule, at]["sure"], (rule, at))
        self.assertEqual("A Singer - A Song", found["music", "radio/song.mp3"]["found"])
        self.assertIn("GTA NIGHT CITY IS NOT APPROVED", found["notice", ""]["note"])
        for k in {f["rule"] for f in got["findings"]}:
            self.assertRegex(got["rules"][k]["from"], r", 20\d\d-\d\d-\d\d$")
            self.assertTrue(got["rules"][k]["link"].startswith("https://"))
            self.assertTrue(got["rules"][k]["says"] and got["rules"][k]["do"], k)
        self.assertIn("advice", got["verdict"])

    def test_a_clean_server_and_the_words_of_the_game(self):
        self.write("server.cfg", 'sv_projectName "Night City Roleplay"\n')
        self.resource("resources/shop", {"shared/vehicles.lua": CARS.replace("BMW", "Ubermacht"), "README.md": "Night City is not approved, sponsored, or endorsed by Rockstar Games.\n",
                                         "server.lua": "local loot = Config.Loot[math.random(3)] -- a loot box\nlocal msg = 'You found scrap'\n",
                                         "words.lua": "Banned = {'porn', 'nsfw', 'hentai', 'nude'}\n"},
                      "shared_script 'shared/vehicles.lua'\nserver_scripts {'server.lua', 'words.lua'}\n")
        got = self.look()
        self.assertEqual([], got["findings"])
        self.assertEqual(["shop/README.md carries the notice"], got["good"])

    def test_encrypted_files_are_said_and_not_read(self):
        res = self.resource("bought", {"a.lua": "x"}, "client_script 'a.lua'\n")
        (res / "a.lua").write_bytes(b"FXAP" + bytes(80))
        self.assertIn("1 resources with files that are encrypted", run("check", res, "--policy", code=0)["not_checked"][0])

    def test_pictures_on_a_sheet_and_one_rule_only(self):
        from fivemforge.clothing import images
        res = self.resource("signs", {"a.lua": "local x = 'Adidas'"}, "client_script 'a.lua'\n")
        import random
        img = images.blank(64, 64, (200, 30, 30, 255))
        img.data[:] = random.Random(1).randbytes(len(img.data))
        img.save(res / "sign.png")
        got = run("check", res, "--policy", "--pictures", self.dir / "look", code=0)
        self.assertEqual(1, len(got["look_at"]))
        self.assertTrue((self.dir / "look/look_01.png").is_file())
        self.assertEqual([], run("check", res, "--policy", "--rule", "music", code=0)["findings"])
        self.assertIn("brands", run("check", res, "--policy", "--rule", "colours", code=2)["fix"])

    def test_the_answer_stays_short_and_the_table_is_whole(self):
        self.resource("many", {f"f{i}.lua": f"a = 'Adidas {i}'\nb = 'https://youtu.be/a{i}'\nc = 'bitcoin {i}'\n" for i in range(40)}, "client_script '*.lua'\n")
        got = run("check", self.dir / "many", "--policy", code=0)
        self.assertLess(len(str(got)), 8000)
        self.assertTrue(set(policy.DO) <= set(policy.rules()))


if __name__ == "__main__":
    unittest.main()

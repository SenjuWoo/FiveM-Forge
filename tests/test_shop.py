"""package --shop: the texts from the files of the resource, nothing invented, nothing of the seller's folder changed."""
import unittest
import zipfile
from unittest import mock

from support import Temp, needs, run

from fivemforge import shop
from fivemforge.registry import COMPONENTS
from fivemforge.resources import Resource

MANIFEST = "version '1.2.0'\ndescription 'Sell what you found'\nshared_script 'config.lua'\nclient_script 'c.lua'\nserver_script 's.lua'\ndependency 'ox_lib'\n"
FILES = {
    "config.lua": "Config = {}\n-- metres from which it opens\nConfig.Distance = 2.5\nConfig.Blip = { sprite = 1, colour = 2 } -- on the map\nConfig.Places = {\n    a = vector3(1.0, 2.0, 3.0),\n}\n",
    "c.lua": "RegisterCommand('sell', function() end, false)\nRegisterCommand('opensell', function() end, false)\nRegisterKeyMapping('opensell', 'Open the counter', 'keyboard', 'E')\n",
    "s.lua": "print('ready')\n",
    "sql/install.sql": "CREATE TABLE `sold` (`id` INT);\n",
    "locales/en.json": "{}",
}


class Shop(Temp):
    def setUp(self):
        super().setUp()
        self.res = self.resource("counter", FILES, MANIFEST)
        no = mock.Mock(probe=lambda: {"ready": False})
        patch = mock.patch.dict(COMPONENTS, {"ffmpeg": no})
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, *more, code=0):
        with mock.patch.object(shop, "_cover", return_value=None):
            return run("package", self.res, "--shop", "--out", self.dir / "dist", *more, code=code)

    def text(self, name: str) -> str:
        return (self.dir / "dist" / "counter-shop" / name).read_text(encoding="utf-8")

    def test_all_texts_come_from_the_files(self):
        before = {p: p.read_bytes() for p in self.res.rglob("*") if p.is_file()}
        d = self.make("--store", "Night Market", "--contact", "discord.gg/example", "--license", "personal")
        self.assertEqual({p: p.read_bytes() for p in self.res.rglob("*") if p.is_file()}, before)
        read = self.text("README.md")
        for part in ("Sell what you found", "`ox_lib`", "sql/install.sql", "| `config.lua` | `Distance` | `2.5` | metres from which it opens |", "on the map", "key **E**: Open the counter", "`/sell`", "ensure counter"):
            self.assertIn(part, read)
        self.assertNotIn("Places", read)
        page = self.text("STORE.md")
        self.assertIn('"Night Market" is not approved, sponsored, or endorsed by Rockstar Games.', page)
        self.assertIn("[say who tried it", page)
        self.assertIn("discord.gg/example", self.text("SUPPORT.md"))
        self.assertNotIn("fill the square brackets in STORE.md and put your contact", self.text("BEFORE-YOU-SELL.md"))
        names = zipfile.ZipFile(d["zip"]).namelist()
        self.assertEqual({"counter/README.md", "counter/INSTALL.md", "counter/SUPPORT.md", "counter/LICENSE", "counter/fxmanifest.lua"} - set(names), set())
        self.assertIn("take pictures in the game", " ".join(d["no_picture"]))
        self.assertIn("ffmpeg", d["clip_is"])
        self.assertTrue((self.dir / "dist" / "counter-shop" / "proof.html").is_file())
        self.make()                                                                # its own folder is written again

    def test_a_readme_and_a_licence_of_the_seller_win(self):
        self.write("counter/README.md", "# My Counter\n\nMine.\n")
        self.write("counter/LICENSE", "my licence")
        d = self.make()
        self.assertEqual((self.text("README.md"), self.text("LICENSE"), d["licence"]), ("# My Counter\n\nMine.\n", "my licence", "LICENSE"))

    def test_no_licence_is_invented(self):
        d = self.make()
        self.assertIn("none", d["licence"])
        self.assertFalse((self.dir / "dist" / "counter-shop" / "LICENSE").exists())
        self.assertIn("choose a licence", self.text("BEFORE-YOU-SELL.md"))

    def test_wrong_calls(self):
        self.assertIn("--shop", run("package", self.res, "--store", "X", code=2)["fix"])
        self.assertIn("no such file", self.make("--license", self.dir / "none.txt", code=2)["error"])
        self.write("dist/counter-shop/STORE.md", "mine")
        (self.dir / "dist" / "counter-shop" / ".sheets").unlink(missing_ok=True)
        self.assertIn("--force", self.make(code=2)["fix"])
        self.resource("other", {"a.lua": "print(1)"}, "client_script 'a.lua'\n")
        self.assertIn("one resource", run("package", self.dir, "--shop", "--out", self.dir / "d", "--force", code=2)["error"])

    def test_one_picture_of_every_moment(self):
        files = [self.dir / n for n in ("live_basket_1920x1080.png", "sheet_live.png", "shop_basket_1920x1080.png", "live_paid_1920x1080.png")]
        self.assertEqual([(t, p.name) for t, p in shop._moments(files)], [("basket", "shop_basket_1920x1080.png"), ("paid", "live_paid_1920x1080.png")])

    def test_settings_without_tables(self):
        self.assertEqual([s[1] for s in shop.settings(Resource(self.res), ["config.lua"])], ["Distance", "Blip"])

    @needs("browser")
    def test_a_cover(self):
        res = self.resource("plain", {"a.lua": "print(1)"}, "description 'A thing'\nclient_script 'a.lua'\n")
        d = run("package", res, "--shop", "--out", self.dir / "dist", code=0)
        self.assertTrue(d["look_at"][0].endswith("cover.png"))


if __name__ == "__main__":
    unittest.main()

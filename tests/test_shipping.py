"""package: what ships, what stays home, what is refused."""
import unittest
import zipfile

from support import FIXTURES, Temp, run


class Package(Temp):
    def make(self, **extra):
        return self.resource("shop", {
            "client.lua": "print('hi')\n", "server.lua": "local data = LoadResourceFile('shop', 'data/prices.json')\nprint(data)\n",
            "data/prices.json": "{}\n", "tests/shop_spec.lua": "error()\n", "README.md": "# shop\n", "LICENSE": "MIT\n",
            "web/package.json": "{}\n", "web/src/App.tsx": "//\n", "web/vite.config.ts": "//\n", "web/dist/index.html": "<html></html>\n",
            "web/dist/app.js": "1\n", "shop.blend": "x", ".luarc.json": "{}", **extra},
            "ui_page 'web/dist/index.html'\nfiles { 'web/dist/**' }")

    def test_only_product_files_ship_and_the_zip_is_reproducible(self):
        res = self.make()
        a = run("package", res, "--out", self.dir / "a", code=0)
        b = run("package", res, "--out", self.dir / "b", code=0)
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertTrue(a["zip"].endswith("shop-1.0.0.zip"))
        with zipfile.ZipFile(a["zip"]) as z:
            names = set(z.namelist())
        self.assertEqual(names, {f"shop/{f}" for f in ("fxmanifest.lua", "client.lua", "server.lua", "data/prices.json", "README.md", "LICENSE",
                                                       "web/dist/index.html", "web/dist/app.js")})
        self.assertIn("web/ (sources)", a["left_out"])

    def test_secrets_are_refused_unless_forced(self):
        hook = "https://discord.com/api/" + "webhooks/123456789012345678/" + "a" * 60
        res = self.make(**{"config.lua": f"Config = {{ hook = '{hook}' }}\n"})
        r = run("package", res, "--out", self.dir / "a", code=2)
        self.assertEqual((r["problems"][0]["file"], r["problems"][0]["line"]), ("config.lua", 1))
        self.assertNotIn(hook, str(r))
        self.assertFalse((self.dir / "a").exists())
        self.assertIn("packed_despite", run("package", res, "--out", self.dir / "a", "--force", code=0))

    def test_a_syntax_error_stops_the_release(self):
        res = self.make(**{"server.lua": "local x = = 1\n"})
        self.assertIn("server.lua:1", run("package", res, "--out", self.dir / "a", code=2)["errors"][0]["at"])

    def test_list_and_keep(self):
        res = self.make()
        self.assertNotIn("tests/shop_spec.lua", run("package", res, "--list", code=0)["ships"]["shop"])
        self.assertIn("tests/shop_spec.lua", run("package", res, "--list", "--keep", "tests/*", code=0)["ships"]["shop"])

    def test_a_map_is_named_for_the_escrow(self):
        res = self.resource("bar", {"stream/bar.ymap": "<CMapData/>", "stream/col/bar.ybn": "x", "shared/config.lua": "Config = {}\n"}, "this_is_a_map 'yes'")
        lines = "'stream/**/*.ymap', 'stream/**/*.ybn'"
        self.assertIn(f"escrow_ignore {{ {lines} }}", str(run("package", res, "--list", code=0)["notes"]))
        manifest = res / "fxmanifest.lua"
        plain = manifest.read_text("utf-8")
        manifest.write_text(plain + "\nescrow_ignore 'shared/*.lua'\n", "utf-8")
        self.assertIn(f"add to escrow_ignore: {lines}", str(run("package", res, "--list", code=0)["notes"]))
        manifest.write_text(plain + f"\nescrow_ignore {{ {lines}, 'shared/*.lua' }}\n", "utf-8")
        self.assertNotIn("escrow", str(run("package", res, "--list", code=0)["notes"]))

    def test_a_map_spec_without_its_models_is_named(self):
        import json
        spec = {"models": {"bar_sign": {"file": "../../art/sign.glb"}, "bar_lamp": "models/lamp.glb"}}
        res = self.resource("bar", {"interior.json": json.dumps(spec), "models/lamp.glb": "x", "data/map.json": "[1]"})
        said = [n for n in run("package", res, "--list", "--keep", "models/*", code=0)["notes"] if "map spec" in n]
        self.assertEqual(len(said), 1)
        self.assertIn("../../art/sign.glb", said[0])
        self.assertNotIn("lamp", said[0])

    def test_a_folder_of_resources_ships_with_what_goes_where(self):
        """The entries in ox_inventory, the picture and the order stayed at home, and people wrote the overview by hand."""
        old = "return {\n\t['water'] = {\n\t\tlabel = 'Water',\n\t},\n}\n"
        new = old[:-2] + "\n\t['kit_wrench'] = {\n\t\tlabel = 'Wrench',\n\t},\n\t['other_pack'] = {\n\t\tlabel = 'Other',\n\t},\n}\n"
        plain = "fx_version 'cerulean'\ngame 'gta5'\nversion '1.0.0'\ndescription 'Part of the kit'\n"
        files = {
            "[ox]/ox_inventory/fxmanifest.lua": plain, "[ox]/ox_inventory/data/items.lua": new, "[ox]/ox_inventory/data/items.lua.bak": old,
            "[ox]/ox_inventory/web/images/kit_wrench.png": "png",
            "[local]/kit_script/fxmanifest.lua": plain + "client_script 'client.lua'\ndependency 'ox_inventory'\n",
            "[local]/kit_script/client.lua": "RegisterCommand('kit', function()\n    print(GetConvar('kit_speed', '1'), GetConvar('kit_webhook', ''), "
                                             "'kit_wrench')\nend, true)\n",
            "[local]/kit_map/fxmanifest.lua": plain + "this_is_a_map 'yes'\n", "[local]/kit_map/stream/kit.ymap": "<CMapData/>",
        }
        for name, text in files.items():
            self.write(f"server/resources/{name}", text)
        self.write("server/server.cfg", 'ensure [local]\nset kit_webhook "https://example.org/x"\nset kit_speed 5\nset other_speed 5\n'
                                        "add_ace identifier.license:abc command.kit allow\n")
        folder = self.dir / "server/resources/[local]"
        r = run("package", folder, "--out", self.dir / "a", "--force", code=0)
        self.assertEqual(r["install"]["adds_to"], {"ox_inventory/data/items.lua": ["kit_wrench"]})
        with zipfile.ZipFile(r["zip"]) as z:
            text, entry = z.read("INSTALL.md").decode(), z.read("add-to-your-server/ox_inventory/data/items.lua").decode()
            self.assertIn("add-to-your-server/ox_inventory/web/images/kit_wrench.png", z.namelist())
        self.assertEqual(entry, "['kit_wrench'] = {\n\tlabel = 'Wrench',\n},\n")
        for line in ("ensure kit_map\nensure kit_script\n", 'set kit_webhook "<your value>"', "set kit_speed 5", "command `/kit`",
                     "needed before: ox_inventory", 'add_ace "<identifier of the player>" command.kit allow'):
            self.assertIn(line, text)
        for word in ("example.org", "abc", "other_speed", "other_pack", "## Database"):
            self.assertNotIn(word, text)
        r = run("package", folder / "kit_script", "--out", self.dir / "a", "--force", code=0)
        self.assertIn("ox_inventory/data/items.lua", str(r["notes"]))
        with zipfile.ZipFile(r["zip"]) as z:
            self.assertNotIn("INSTALL.md", z.namelist())

    def test_fixture_packs(self):
        run("package", FIXTURES / "shop", "--out", self.dir, code=0)


if __name__ == "__main__":
    unittest.main()

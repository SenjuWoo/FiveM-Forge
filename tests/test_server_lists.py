"""catalog, clothing catalog and ped scan on the layouts real servers use, and on what is broken or missing."""
from __future__ import annotations

import json
import sys
import unittest

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))

from fivemforge import pictures, vanilla  # noqa: E402
from fivemforge.clothing import names, numbers, ped_catalog  # noqa: E402
from fivemforge.maps.canvas import Canvas  # noqa: E402

SHOP = "<ShopPedApparel><pedName>mp_m_freemode_01</pedName><dlcName>{0}</dlcName><fullDlcName>mp_m_freemode_01_{0}</fullDlcName></ShopPedApparel>"


def shop_lines(*packs: str) -> str:
    return "files { '*.meta' }\n" + "".join(f"data_file 'SHOP_PED_APPAREL_META_FILE' 'mp_m_freemode_01_{p}.meta'\n" for p in packs)


class ClothingOrder(Temp):
    def pack(self, resource: str, *collections: str, items: int = 1):
        files = {f"mp_m_freemode_01_{c}.meta": SHOP.format(c) for c in collections}
        files |= {f"stream/mp_m_freemode_01_{c}^jbib_{i:03d}_{'r' if i else 'u'}.ydd": "RSC7" for c in collections for i in range(items)}
        self.resource(f"resources/{resource}", files, shop_lines(*collections))

    def rows(self, *more):
        got = run("clothing", "catalog", self.dir, "--slot", "jbib", "--ped", "male", *more, code=0)
        return got, {r["collection"]: r["ranges"]["jbib"].split()[0] for r in got["collections"]}

    def test_numbers_follow_the_start_order_then_the_manifest_lines(self):
        self.pack("a_late", "one", items=2)
        self.pack("z_early", "beta", "alpha")
        self.pack("never", "ghost", items=5)
        self.write("server.cfg", "ensure z_early\nensure a_late\n")
        first = numbers.totals(names.PEDS["m"])["jbib"]
        got, ranges = self.rows()
        self.assertEqual({"beta": f"{first}-{first}", "alpha": f"{first + 1}-{first + 1}", "one": f"{first + 2}-{first + 3}"}, ranges)
        self.assertEqual(first + 4, got["totals"]["mp_m_freemode_01:jbib"])  # what is not started has no numbers

    def test_an_unreadable_pack_makes_what_follows_uncertain(self):
        self.resource("resources/a_locked", {"mp_m_freemode_01_dark.meta": SHOP.format("dark"), "stream/mp_m_freemode_01_dark.ymt": "FXAP", ".fxap": "FXAP"},
                      shop_lines("dark"))
        self.pack("b_open", "open")
        self.write("server.cfg", "ensure a_locked\nensure b_open\n")
        got, _ = self.rows()
        self.assertIn("a_locked registers dark", got["collections"][0]["uncertain"])
        self.assertTrue(got["notes"])

    def test_the_build_comes_from_option_profile_or_server(self):
        self.pack("a", "one")
        self.write("server.cfg", "sv_enforceGameBuild 2802\nensure a\n")
        self.assertEqual(2802, self.rows()[0]["build"])
        self.write(".fivemforge.json", '{"build": "3095"}')
        self.assertEqual(3095, self.rows()[0]["build"])
        self.assertEqual(numbers.NEWEST, self.rows("--build", numbers.NEWEST)[0]["build"])
        for wrong in ('{"build": "abc"}', '{"build": true}', '{"ignore_dirs": 5}', '{"ignore_dirs": "old"}', "{"):
            with self.subTest(wrong):
                self.write(".fivemforge.json", wrong)
                run("clothing", "catalog", self.dir, code=2)
                run("catalog", self.dir, code=2)
                run("ped", "scan", self.dir, code=2)

    def test_ids_of_the_base_game_and_of_a_pack(self):
        self.pack("a", "my-pack", items=2)
        self.write("server.cfg", "ensure a\n")
        for text in ("m/base/jbib_003", "m/jbib_003", "m/jbib 3"):
            for server in ((), ("--server", self.dir)):
                with self.subTest(text, server=bool(server)):
                    got = run("clothing", "id", text, *server, code=0)
                    self.assertEqual(3, got["global"])
                    self.assertTrue(got["model"].endswith("^jbib_003_u.ydd"))
        self.assertTrue(run("clothing", "id", "m/uppr_000", "--server", self.dir, code=0)["model"].endswith("uppr_000_r.ydd"))
        got = run("clothing", "id", "m/my-pack/jbib_001", "--server", self.dir, code=0)
        self.assertTrue(got["skin"])
        self.assertTrue(got["model"].endswith("^jbib_001_r.ydd"))
        run("clothing", "id", "m/my-pack/jbib_002", "--server", self.dir, code=2)

    def test_wrong_words_are_named(self):
        self.pack("a", "one")
        for args in (("--slot", "nonsense"), ("--pack", "nope"), ("--range", "0-3"), ("--out", self.dir / "x.png")):
            with self.subTest(args[0]):
                self.assertTrue(run("clothing", "catalog", self.dir, *args, code=2)["fix"])
        out = ("--slot", "jbib", "--ped", "male", "--out", self.dir / "x.png")
        self.assertIn("numbered 0 to", run("clothing", "catalog", self.dir, *out, "--range", "9000-9010", code=2)["error"])


class Pictures(Temp):
    def test_a_picture_of_somebody_else_stays(self):
        out = self.write("mine.png", "holiday")
        with self.assertRaises(Exception):
            pictures.place(out, "x.png")
        self.assertEqual(out.resolve(), pictures.place(out, "x.png", force=True))
        Canvas(4, 4).save(out)
        self.assertFalse(pictures.ours(out))
        pictures.sign(out)
        pictures.sign(out)
        self.assertEqual(1, out.read_bytes().count(pictures.CHUNK))
        self.assertEqual(out.resolve(), pictures.place(out, "x.png"))
        self.assertEqual((self.dir / "sheet.png").resolve(), pictures.place(self.dir, "sheet.png"))
        for wrong in ("a.jpg", "a.webp"):
            with self.assertRaises(Exception):
                pictures.place(self.dir / wrong, "x.png")

    @needs("ffmpeg")
    def test_transparent_pixels_show_the_tile(self):
        from fivemforge.clothing.images import Image
        icon = Image(8, 8, bytearray(bytes((255, 0, 0, 255)) * 32 + bytes((0, 255, 0, 0)) * 32)).save(self.dir / "icon.png")
        got = pictures.tile(icon, 8, 8)
        self.assertGreater(got[0], 200)
        self.assertLess(max(abs(a - b) for a, b in zip(got[-3:], pictures.TILE)), 6)


class Lists(Temp):
    def test_items_of_ox_inventory(self):
        self.resource("resources/ox_inventory", {
            "data/items.lua": """
                return {
                    ['burger'] = {
                        label = 'Burger',
                        weight = 220,
                        client = { image = 'burger_chicken.png', status = { hunger = 200000 } },
                    },
                    ["käse"] = { label = "Käse", weight = 100, stack = false },
                }""",
            "data/weapons.lua": """return { Weapons = { ['WEAPON_PISTOL'] = { label = 'Pistol', weight = 1130 } },
                Components = { ['at_flashlight'] = { label = 'Light', weight = 120 } }, Ammo = { ['ammo-9'] = { label = '9mm', weight = 7 } } }""",
            "web/images/burger_chicken.png": "x",
        })
        self.resource("resources/shop", {"server.lua": """
            exports.ox_inventory:AddItem(source, 'burger', 1)
            exports.ox_inventory:AddItem(source, 'ammo-9', 1)
            exports.ox_inventory:AddItem(source, 'WEAPON_PISTOL', 1)
            exports.ox_inventory:AddItem('stash_1', item, 1)
            exports.ox_inventory:RemoveItem(source, 'at_' .. kind, 1)
            menu:AddItem('Sell all')
            --[[ exports.ox_inventory:AddItem(source, 'old_thing', 1) ]]
            exports.ox_inventory:AddItem(source, 'burgr', 1)
        """, "tests/shop_spec.lua": "exports.ox_inventory:AddItem(source, 'only_a_test', 1)"})
        got = run("catalog", self.dir, "items", "--full", code=0)
        by = {i["name"]: i for i in got["items"]}
        self.assertEqual({"burger", "käse", "WEAPON_PISTOL", "at_flashlight", "ammo-9"}, set(by))
        self.assertEqual((220, True, True), (by["burger"]["weight"], by["burger"]["has_image"], by["burger"]["stack"]))
        self.assertFalse(by["käse"]["stack"])
        self.assertEqual(1, run("catalog", self.dir, "items", "Käse", code=0)["total"])
        self.assertEqual(["WEAPON_PISTOL"], [w["name"] for w in run("catalog", self.dir, "weapons", code=0)["weapons"]])
        found = run("catalog", self.dir, "--check", "--full", code=0)["findings"]
        self.assertEqual(["no item is called 'burgr'"], [f["message"] for f in found if f["rule"] == "ITEM-UNKNOWN"])

    def test_the_lists_of_qb_core(self):
        self.resource("resources/qb-core", {
            "shared/items.lua": """QBShared = QBShared or {}
                QBShared.Items = {
                    weapon_knife = { name = 'weapon_knife', label = 'Knife', weight = 1000, type = 'weapon', image = 'weapon_knife.png', unique = true },
                    lockpick = { name = 'lockpick', label = 'Lockpick', weight = 300, image = 'https://x.invalid/lockpick.png' },
                }
                QBShared.Items['extra'] = { label = 'Extra', weight = 1 }""",
            "shared/weapons.lua": "QBShared.Weapons = { [`weapon_pistol`] = { name = 'weapon_pistol', label = 'Walther P99' } }",
            "shared/vehicles.lua": """local Vehicles = {
                    {
                        model = 'notacar99',
                        name = 'Nope',
                        price = 1000,
                        category = 'compacts',
                    },
                }""",
            "shared/jobs.lua": """return { police = { label = 'Police', type = 'leo', grades = {
                [0] = { name = 'Recruit', payment = 50 }, [4] = { name = 'Chief', isboss = true, payment = 150 } } } }""",
        })
        items = {i["name"]: i for i in run("catalog", self.dir, "items", "--full", code=0)["items"]}
        self.assertEqual({"weapon_knife", "lockpick", "extra", "weapon_pistol"}, set(items))
        self.assertTrue(items["lockpick"]["has_image"])
        self.assertFalse(items["weapon_knife"]["stack"])
        self.assertEqual({"WEAPON_KNIFE", "WEAPON_PISTOL"}, {w["name"] for w in run("catalog", self.dir, "weapons", code=0)["weapons"]})
        car = run("catalog", self.dir, "vehicles", code=0)["vehicles"][0]
        self.assertEqual(("notacar99", 1000, "compacts", "missing"), tuple(car[k] for k in ("model", "price", "category", "source")))
        grades = run("catalog", self.dir, "jobs", code=0)["jobs"][0]["grades"]
        self.assertEqual([("0", None), ("4", True)], [(g["grade"], g.get("isboss")) for g in grades])

    def test_no_list_is_said_and_not_counted_as_nothing(self):
        self.resource("resources/es_extended", {"server.lua": "print(1)"})
        self.assertIn("no item list was understood", run("catalog", self.dir, "items", code=0)["notes"][0])
        self.assertIn("ESX", run("catalog", self.dir, "jobs", code=0)["notes"][0])
        self.write(".fivemforge.json", json.dumps({"catalog": {"items": "resources/none.lua"}}))
        self.assertIn("is not there", " ".join(run("catalog", self.dir, "items", code=0)["notes"]))
        self.write(".fivemforge.json", json.dumps({"catalog": {"items": 5}}))
        run("catalog", self.dir, "items", code=2)

    def test_emotes(self):
        self.resource("resources/emotes", {"AnimationList.lua": """
            RP = {}
            RP.Expressions = { ["Angry"] = { "Expression", "mood_angry_1" } }
            RP.Dances = {
                wave = { "dict@a", "clip_a", "Don't { move" },
                ["it's"] = {
                    "dict@b",
                    "clip_b",
                    "It's",
                    AnimationOptions = { Prop = 'prop_a', PropBone = 60309, EmoteLoop = true },
                },
            }
            RP.Emotes = { ["smoke"] = { "Scenario", "WORLD_HUMAN_SMOKING", "Smoke" } }""",
            "AnimationListCustom.lua": 'CustomDP = {}\nCustomDP.Emotes = { ["mine"] = { "dict@c", "clip_c", "Mine" } }\n'})
        got = {e["name"]: e for e in run("catalog", self.dir, "emotes", "--full", code=0)["emotes"]}
        self.assertEqual({"angry", "wave", "it's", "smoke", "mine"}, set(got))
        self.assertEqual("Don't { move", got["wave"]["label"])
        self.assertEqual(("prop_a", 60309, "Dances"), (got["it's"]["prop"], got["it's"]["bone"], got["it's"]["category"]))
        self.assertEqual("WORLD_HUMAN_SMOKING", got["smoke"]["scenario"])
        self.assertNotIn("dict", got["smoke"])

    @needs("gamedata")
    def test_every_blip_has_its_own_fields(self):
        self.resource("resources/blips", {"client.lua": """
            local a = AddBlipForCoord(1.0, 2.0, 3.0)
            SetBlipSprite(a, 52)
            local b = AddBlipForCoord(vector3(4.0, 5.0, 6.0))
            SetBlipSprite(b, 60)
            SetBlipColour(b, 3)
            BeginTextCommandSetBlipName('STRING')
            AddTextComponentSubstringPlayerName('Station')
            EndTextCommandSetBlipName(b)
            Config = { Shops = {
                { name = 'Corner', coords = vec3(7.0, 8.0, 9.0), blip = { sprite = 59, colour = 2 } },
                { name = 'Other', blip = { sprite = 61 } },
            } }""",
            "app.js": "// SetBlipSprite(x, 1)\nSetBlipSprite(shop, 77); SetBlipColour(shop, 5)\n"})
        rows = [(b["sprite"], b.get("color"), b.get("color_name"), b.get("label"), b.get("coords")) for b in run("catalog", self.dir, "blips", code=0)["blips"]]
        self.assertEqual({
            (77, 5, "Yellow", None, None),
            (52, None, None, None, (1, 2, 3)),
            (60, 3, "Blue", "Station", (4, 5, 6)),
            (59, 2, "Green", "Corner", (7, 8, 9)),
            (61, None, None, "Other", None),
        }, {(a, b, c, d, tuple(e) if e else None) for a, b, c, d, e in rows})

    def test_sound_files_and_their_numbers(self):
        self.resource("resources/engine", {"audioconfig/Car_game.dat151.rel": "x", "sfx/dlc_car/car.awc": "x"},
                      "data_file 'AUDIO_GAMEDATA' 'audioconfig/car_game.dat'\ndata_file 'AUDIO_WAVEPACK' 'sfx/dlc_car'\n"
                      "data_file 'AUDIO_SOUNDDATA' 'audioconfig/car_sounds.dat'\n")
        got = run("catalog", self.dir, "sounds", code=0)["missing_audio_refs"]
        self.assertEqual(["engine: AUDIO_SOUNDDATA -> audioconfig/car_sounds.dat"], got["items"])

    def test_check_names_folders_and_missing_copies(self):
        self.resource("resources/[a]/twin", {})
        self.resource("resources/[b]/twin", {})
        self.resource("resources/[old]/twin", {})
        self.resource("resources/m", {"shared.lua": "return 1\n"})
        self.write(".fivemforge.json", json.dumps({"ignore_dirs": ["[old]"], "mirrors": [["resources/m/shared.lua", "resources/gone/shared.lua"]]}))
        found = {f["rule"]: f for f in run("catalog", self.dir, "--check", code=1)["findings"]}
        self.assertEqual("resources/[a]/twin, resources/[b]/twin", found["RES-DUPLICATE"]["at"])
        self.assertIn("gone/shared.lua", found["MIRROR-DRIFT"]["message"])

    def test_a_kit_without_a_name_or_id_is_no_crash(self):
        for i, item in enumerate(("<id value='5'/>", "<kitName>5_x</kitName>", "")):
            self.resource(f"resources/kit{i}", {"carcols.meta": f"<CVehicleModelInfoVarGlobal><Kits><Item>{item}</Item></Kits></CVehicleModelInfoVarGlobal>"})
        got = run("catalog", self.dir, "--check", code=1)
        self.assertEqual(3, len([f for f in got["findings"] if f["rule"] == "VEHICLE-KIT-CLASH"]))

    def test_paths_and_options_that_mean_nothing(self):
        self.resource("resources/a", {"a.lua": ""})
        run("catalog", self.dir / "resources/a/a.lua", code=2)
        (self.dir / "empty").mkdir()
        run("catalog", self.dir / "empty", code=2)
        run("catalog", self.dir, "vehicles", "--out", self.dir / "x.png", code=2)
        run("catalog", self.dir, "items", "--out", self.dir / "x.png", code=2)
        self.assertFalse((self.dir / "x.png").exists())

    def test_default_answers_stay_short(self):
        rows = "".join(f"    ['thing_{i}'] = {{ label = 'A thing with number {i}', weight = {i}, description = 'x' }},\n" for i in range(400))
        self.resource("resources/inv", {"data/items.lua": "return {\n" + rows + "}"})
        for args in (("items",), ("--check",)):
            self.assertLess(len(json.dumps(run("catalog", self.dir, *args, code=0))), 8192)


class Peds(Temp):
    def test_who_is_who(self):
        def who(name, **row):
            return ped_catalog.describe_ped(name, row)
        self.assertEqual("Popov", who("ig_popov")["who"])
        self.assertEqual("Popov, cutscene", who("csb_popov")["who"])
        self.assertEqual("Go Postal Driver (Postal Worker)", who("s_m_m_postal_02", label="Go Postal Driver")["who"])
        self.assertEqual("LSPD Police Officer", who("s_m_y_cop_01", label="LSPD")["who"])
        self.assertEqual("Andy Moon", who("u_m_y_hippie_01", label="Andy Moon")["who"])
        self.assertEqual("Casino Staff", who("s_f_y_casino_01")["who"])
        for name in ("ig_paige", "csb_paige", "ig_talina"):
            self.assertEqual("female", who(name, ped_type="civmale")["gender"])
        self.assertEqual("Gang Male", who("g_m_importexport_01")["category"])
        self.assertEqual("Fooliganz (Gang Female)", who("g_f_m_fooliganz_01")["who"])

    @needs("gamedata")
    def test_every_name_in_the_table_exists(self):
        self.assertEqual([], [n for n in ped_catalog._EXACT_WHO if n not in ped_catalog._vanilla_rows()])

    @needs("gamedata")
    def test_scan_reads_every_way_to_name_a_ped(self):
        self.resource("resources/npc", {
            "client.lua": """
                CreatePed(4, GetHashKey('a_f_y_bevhills_01'), 1.0, 2.0, 3.0, 0.0, false, false)
                SetPlayerModel(PlayerId(), joaat('player_one'))
                CreatePed(4, `my_missing_guard`, spot, 0.0, false, false)
                --[[ CreatePed(4, 'a_m_y_commented_01', 0, 0, 0, 0, false, false) ]]
                local model = 'player_controls'
                local car = { model = 'cs_prefix_of_mine', driver = 'hc_not_a_ped' }
                Config = {
                    peds = {
                        'a_m_y_hipster_01',
                        `s_m_y_cop_01`,
                    },
                    Clerk = {
                        coords = vector4(10.0, 20.0, 30.0, 90.0),
                        npcModel = 'ig_typo_name',
                        scenario = 'WORLD_HUMAN_SMOKING',
                    },
                }""",
            "app.js": "/* model: 'a_m_y_old_01' */\nconst cfg = { \"pedModel\": 'ig_bankman', npcs: ['a_c_cat_01', 'a_c_husky'] }\n",
            "peds.json": '{"ped": "u_m_y_babyd"}',
        })
        got = run("ped", "scan", self.dir, "--full", code=1)
        rows = {p["model"]: p for p in got["peds"]}
        self.assertEqual({"my_missing_guard", "ig_typo_name"}, {n for n, p in rows.items() if not p["valid"]})
        self.assertEqual({"a_f_y_bevhills_01", "player_one", "a_m_y_hipster_01", "s_m_y_cop_01", "ig_bankman", "a_c_cat_01", "a_c_husky", "u_m_y_babyd"},
                         {n for n, p in rows.items() if p["valid"]})
        self.assertEqual("npc/client.lua:2", rows["a_f_y_bevhills_01"]["at"][0])
        self.assertEqual([1, 2, 3], rows["a_f_y_bevhills_01"]["coords"])
        self.assertEqual(([10, 20, 30], "WORLD_HUMAN_SMOKING"), (rows["ig_typo_name"]["coords"], rows["ig_typo_name"]["scenario"]))
        self.assertFalse(got["peds"][0]["valid"])  # what is wrong comes first
        rule = next(f for f in run("catalog", self.dir, "--check", code=1)["findings"] if f["rule"] == "PED-UNKNOWN")
        self.assertRegex(rule["at"], r"^npc/client\.lua:\d+$")

    @needs("gamedata")
    def test_a_ped_of_a_newer_build(self):
        late = next(n for n, r in ped_catalog._vanilla_rows().items() if str(r["build"]).isdigit() and int(r["build"]) > 3000)
        self.resource("resources/npc", {"client.lua": f"CreatePed(4, `{late}`, 1.0, 2.0, 3.0, 0.0, false, false)"})
        self.write("server.cfg", "sv_enforceGameBuild 2802\nensure npc\n")
        self.assertIn("needs game build", run("ped", "scan", self.dir, code=1)["peds"][0]["issue"])
        run("ped", "scan", self.dir, "--build", 3889, code=0)

    @unittest.skipUnless(vanilla.ready(), "fivemforge vanilla index")
    @needs("rage", "blender")
    def test_variants_of_a_packed_ped(self):
        out = self.dir / "p.png"
        got = run("ped", "view", "a_f_y_bevhills_01", "--variant", 1, "--size", 192, "--out", out, code=0)
        self.assertGreater(got["peds"][0]["variants"], 1)
        one = out.read_bytes()
        got = run("ped", "view", "a_f_y_bevhills_01", "--variant", 90, "--size", 192, "--out", out, code=0)
        self.assertEqual(["a_f_y_bevhills_01"], got["without_this_variant"])
        self.assertNotEqual(one, out.read_bytes())

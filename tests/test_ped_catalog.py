"""Tests for 0.4.0: ped identity/search/NPC scanner, universal preview routing, catalog peds/blips/emotes/ignore_dirs and 4 new checks, live attach/ped helpers."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fivemforge import place_view
from fivemforge.clothing import ped_catalog
from fivemforge.server import live
from support import Temp, needs, ready, run


class PedCatalogTests(Temp):
    def test_describe_and_find_addon_peds(self):
        # Identity decoding never returns empty `who`
        card = ped_catalog.describe_ped("s_m_y_cop_01", {"label": "LSPD", "ped_type": "cop", "group": "service male"})
        self.assertTrue(card["who"])
        self.assertEqual(card["gender"], "male")
        unknown = ped_catalog.describe_ped("a_f_y_customthing_99")
        self.assertIn("Ambient Young Female", unknown["who"])
        self.assertEqual(unknown["gender"], "female")

        # Add-on ped resource discovered by `ped find --server` (works without gamedata)
        addon_dir = self.resource("my_guard_ped", {
            "peds.meta": (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<CPedModelInfo__InitDataList><InitDatas><Item>'
                '<Name>custom_guard_01</Name><Pedtype>CIVMALE</Pedtype>'
                '<MovementClipSet>move_m@generic</MovementClipSet>'
                '<PedVoiceGroup>SILENT_PVG</PedVoiceGroup>'
                '<RelationshipGroup>CIVMALE</RelationshipGroup>'
                '</Item></InitDatas></CPedModelInfo__InitDataList>\n'
            ),
        })
        self.assertTrue(addon_dir.is_dir())
        r = run("ped", "find", "custom_guard_01", "--server", self.dir, code=0)
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["peds"][0]["source"], "my_guard_ped")

    @needs("gamedata")
    def test_find_vanilla_peds(self):
        r_cop = run("ped", "find", "cop", "--gender", "female", code=0)
        self.assertTrue(r_cop["total"] >= 1)
        for p in r_cop["peds"]:
            self.assertEqual(p["gender"], "female")
            self.assertTrue(p["who"])

    def test_ped_scan_and_ignore_dirs(self):
        (self.dir / ".fivemforge.json").write_text(
            json.dumps({"build": 3000, "ignore_dirs": ["ignored_bak"]}),
            encoding="utf-8",
        )
        res = self.resource(
            "npc_shop",
            {
                "client.lua": (
                    "local cfg = { pedModel = 'ig_bankman', coords = vector4(10.0, 20.0, 30.0, 90.0), scenario = 'WORLD_HUMAN_STAND_IMPATIENT' }\n"
                    "local bad = CreatePed(4, 's_m_y_notarealped_99', 1.0, 2.0, 3.0, 0.0, false, false)\n"
                )
            },
        )
        self.assertTrue(res.is_dir())
        # Ignored backup directory should not be scanned
        bak = self.dir / "ignored_bak" / "npc_shop"
        bak.mkdir(parents=True)
        (bak / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\nclient_script 'main.lua'\n", encoding="utf-8")
        (bak / "main.lua").write_text("CreatePed(4, 'a_m_y_ignored_01', 0, 0, 0, 0, false, false)\n", encoding="utf-8")

        r = run("ped", "scan", self.dir, code=1 if ready("gamedata") else 0)
        models = {p["model"] for p in r["peds"]}
        self.assertIn("ig_bankman", models)
        self.assertIn("s_m_y_notarealped_99", models)
        self.assertNotIn("a_m_y_ignored_01", models)
        if ready("gamedata"):
            self.assertEqual(r["counts"]["unknown_peds"], 1)
        else:  # named, and not judged
            self.assertEqual((0, None), (r["counts"]["unknown_peds"], next(p["valid"] for p in r["peds"] if p["model"] == "s_m_y_notarealped_99")))
            self.assertIn("setup gamedata", r["note"])


class CatalogV4Tests(Temp):
    def test_emotes_blips_ignore_dirs_and_checks(self):
        (self.dir / ".fivemforge.json").write_text(
            json.dumps({"ignore_dirs": ["private"]}),
            encoding="utf-8",
        )
        # Ignored duplicate snapshot
        priv = self.dir / "private" / "snap" / "alpha"
        priv.mkdir(parents=True)
        (priv / "fxmanifest.lua").write_text("fx_version 'cerulean'\ngame 'gta5'\n", encoding="utf-8")

        # Resource alpha: emote table, blip, bad ped, bad scenario, carcols kit 500
        alpha = self.resource(
            "alpha",
            {
                "client.lua": (
                    "local b = AddBlipForCoord(100.0, 200.0, 30.0)\n"
                    "SetBlipSprite(b, 60)\n"
                    "SetBlipColour(b, 3)\n"
                    "local p = CreatePed(4, 's_m_y_bogusped_01', 0, 0, 0, 0, false, false)\n"
                    "TaskStartScenarioInPlace(p, 'WORLD_FAKE_SCENARIO_XYZ', 0, true)\n"
                ),
                "shared/animations.lua": (
                    "RP = {}\n"
                    "RP.Emotes = {\n"
                    '    ["wave"] = { "friends@frj@ig_1", "wave_a", "Wave" },\n'
                    "}\n"
                    "RP.PropEmotes = {\n"
                    '    ["coffee"] = { "amb@world_human_aa_coffee@base", "base", "Coffee", AnimationOptions = { Prop = "p_amb_coffeecup_01", PropBone = 28422 } },\n'
                    "}\n"
                ),
                "carcols.meta": "<CVehicleModelInfoVarGlobal><Kits><Item><id value='500'/></Item></Kits></CVehicleModelInfoVarGlobal>",
            },
        )
        st = alpha / "stream"
        st.mkdir(exist_ok=True)
        (st / "big_car.ytd").write_bytes(b"BAD!")

        # Resource beta: duplicate carcols kit 500
        self.resource(
            "beta",
            {
                "carcols.meta": "<CVehicleModelInfoVarGlobal><Kits><Item><id value='500'/></Item></Kits></CVehicleModelInfoVarGlobal>",
            },
        )

        # Summary includes new fields and ignores private/
        summ = run("catalog", self.dir, code=0)
        self.assertEqual(summ["counts"]["resources"], 2)
        self.assertEqual(summ["counts"]["emotes"], 2)
        self.assertEqual(summ["counts"]["blips"], 1)
        self.assertEqual(summ["counts"]["peds_unknown"], 1 if ready("gamedata") else 0)

        em = run("catalog", self.dir, "emotes", "coffee", code=0)
        self.assertEqual(em["total"], 1)
        self.assertEqual(em["emotes"][0]["prop"], "p_amb_coffeecup_01")
        self.assertEqual(em["emotes"][0]["bone"], 28422)

        bl = run("catalog", self.dir, "blips", code=0)
        self.assertEqual(bl["total"], 1)
        self.assertEqual(bl["blips"][0]["sprite"], 60)
        if ready("gamedata"):
            self.assertTrue(bl["blips"][0]["sprite_name"])

        chk = run("catalog", self.dir, "--check", "--full", code=1)
        rules = {f["rule"] for f in chk["findings"]}
        self.assertNotIn("RES-DUPLICATE", rules)
        self.assertEqual(ready("gamedata"), "PED-UNKNOWN" in rules)
        self.assertIn("STREAM-FILE", rules)
        self.assertIn("VEHICLE-KIT-CLASH", rules)
        if ready("gamedata"):
            self.assertIn("SCENARIO-UNKNOWN", rules)


class PreviewAndLiveHelpersTests(unittest.TestCase):
    def test_bone_id_and_known_ped(self):
        self.assertEqual(live.resolve_bone_id("PH_R_Hand"), 28422)
        self.assertEqual(live.resolve_bone_id("SKEL_Head"), 31086)
        self.assertEqual(live.resolve_bone_id("57005"), 57005)
        self.assertTrue(ped_catalog.is_known_ped("s_m_y_cop_01"))
        self.assertFalse(ped_catalog.is_known_ped("totally_fake_ped_xyz"))

    @needs("gamedata")
    def test_weapon_model_resolution(self):
        self.assertEqual(place_view._resolve_weapon_model("WEAPON_PISTOL").lower(), "w_pi_pistol")


if __name__ == "__main__":
    unittest.main()

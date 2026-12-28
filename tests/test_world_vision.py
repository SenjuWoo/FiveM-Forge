"""Tests for FiveM-Forge 0.2.0 world vision, MLO multi-interior/annotation/placement checks, refs/atlas, ymt merge, and project profiles."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import place  # noqa: E402
from fivemforge.maps import check as mapcheck, edit, merge, meta, plan  # noqa: E402
from fivemforge.util import ForgeError  # noqa: E402


def _make_mlo_ytyp(name: str, room_name: str = "main", size=(10.0, 8.0, 3.0), entities=(), portals=()) -> dict:
    w, d, h = size
    limbo = meta.new("CMloRoomDef", name="limbo", bbMin=(0.0, 0.0, 0.0), bbMax=(w, d, h), portalCount=len(portals))
    room = meta.new("CMloRoomDef", name=room_name, bbMin=(0.0, 0.0, 0.0), bbMax=(w, d, h),
                    timecycleName="int_extlight_small", flags=96, portalCount=len(portals),
                    attachedObjects=list(range(len(entities))))
    mlo = meta.new("CMloArchetypeDef", name=name, textureDictionary=name, physicsDictionary=name, assetName=name,
                   bbMin=(0.0, 0.0, 0.0), bbMax=(w, d, h), bsCentre=(w / 2, d / 2, h / 2), bsRadius=float(max(w, d)),
                   entities=list(entities), rooms=[limbo, room], portals=list(portals))
    return meta.new("CMapTypes", name=name, archetypes=[mlo])


def _make_mlo_ymap(map_name: str, mlo_name: str, pos=(100.0, 200.0, 30.0)) -> dict:
    inst = meta.new("CMloInstanceDef", archetypeName=mlo_name, flags=1572864, guid=1, position=pos,
                    lodDist=150.0, lodLevel="LODTYPES_DEPTH_ORPHANHD")
    return meta.new(
        "CMapData", name=map_name, contentFlags=8,
        streamingExtentsMin=(pos[0] - 100, pos[1] - 100, pos[2] - 100),
        streamingExtentsMax=(pos[0] + 100, pos[1] + 100, pos[2] + 100),
        entitiesExtentsMin=pos,
        entitiesExtentsMax=(pos[0] + 10, pos[1] + 8, pos[2] + 3),
        physicsDictionaries=[mlo_name],
        entities=[inst],
    )


def _entity(model: str, pos=(2.0, 2.0, 0.0)) -> dict:
    return meta.new("CEntityDef", archetypeName=model, flags=32, guid=10, position=pos, lodDist=40.0)


class BuildingInspector(unittest.TestCase):
    def test_high_and_medium_detail_collision_beside_the_base(self):
        rows = ["dt1_15_0.ybn", "hi@dt1_15_0.ybn", "ma@dt1_15_0.ybn", "unrelated_99.ybn"]
        with mock.patch.object(place, "_touching", return_value=rows):
            got = place._ybn_for((0.0,) * 3, (1.0,) * 3, "dt1_15_building")
        self.assertEqual(got, rows[:3], "the base, the high-detail and the medium-detail ybn all belong to the building")

    def test_merged_block_warning_and_fit(self):
        objs = [
            {"model": "dt1_block_strip", "kind": "prop", "away": 2.0, "at": [100.0, 200.0, 30.0], "heading": 15.0,
             "size": [45.0, 18.0, 12.0], "_box": ((77.5, 191.0, 24.0), (122.5, 209.0, 36.0)), "ymap": "hei_dt1_01", "parent": ("hei_dt1_01_lod", 0)},
            {"model": "dt1_small_kiosk", "kind": "prop", "away": 5.0, "at": [110.0, 200.0, 30.0], "heading": 0.0,
             "size": [8.0, 6.0, 4.0], "_box": ((106.0, 197.0, 28.0), (114.0, 203.0, 32.0)), "ymap": "hei_dt1_01", "parent": None},
        ]
        with mock.patch.object(place, "solid", return_value=([{"z": 30.0, "material": "CONCRETE", "ybn": "dt1_01"}], [])), \
                mock.patch.object(place, "objects", return_value=objs), \
                mock.patch.object(place, "far_models", return_value=None), \
                mock.patch.object(place, "_touching", side_effect=lambda kind, lo, hi: ["dt1_01"] if kind == "ybn" else ["hei_dt1_occl_01"]), \
                mock.patch.object(place, "gaps", return_value=[[-190.0, 28.0]]):
            res = place.building(100.0, 200.0, 30.0, 35.0)
        self.assertEqual(len(res["buildings"]), 2)
        b0, b1 = res["buildings"]
        self.assertTrue(b0["merged_block"])
        self.assertIn("merged_warning", b0)
        self.assertEqual(b0["occluders"], ["hei_dt1_occl_01"])
        self.assertEqual(b0["interior_fit"]["max_size"], [44.2, 17.2, 11.6])
        self.assertFalse(b1["merged_block"])
        self.assertNotIn("merged_warning", b1)


class MultiInteriorAndRefs(Temp):
    def _build_server(self):
        a_ytyp = meta.to_xml(_make_mlo_ytyp("shop_alpha", "alpha_main", entities=[_entity("prop_off_chair_01", (2.0, 2.0, 0.0))]))
        b_ytyp = meta.to_xml(_make_mlo_ytyp("shop_beta", "beta_lobby", entities=[_entity("prop_table_03", (4.0, 3.0, 0.0))]))
        a_ymap = meta.to_xml(_make_mlo_ymap("shop_alpha_milo", "shop_alpha", (100.0, 200.0, 30.0)))
        b_ymap = meta.to_xml(_make_mlo_ymap("shop_beta_milo", "shop_beta", (140.0, 220.0, 30.0)))
        mlo_res = self.resource("resources/my_shops", {
            "stream/shop_alpha.ytyp.xml": a_ytyp,
            "stream/shop_beta.ytyp.xml": b_ytyp,
            "stream/shop_alpha_milo.ymap.xml": a_ymap,
            "stream/shop_beta_milo.ymap.xml": b_ymap,
        }, "this_is_a_map 'yes'")
        self.resource("resources/my_scripts", {
            "config.lua": (
                "local desk = vector3(103.0, 202.0, 31.0)\n"
                "-- local ignored = vector3(104.0, 202.0, 31.0)\n"
                "local beta = { x = 143.5, y = 222.5, z = 30.5 }\n"
                "local ui = vector3(0.2, 0.5, 0.0)\n"
            ),
        })
        return mlo_res

    def test_pick_interior_and_annotated_plan(self):
        mlo_res = self._build_server()
        files = mapcheck.load(mapcheck.files(mlo_res), mlo_res)
        mlos = [a for _, m in files.types.values() for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"]
        self.assertEqual(plan.pick_interior(mlos, "beta")["name"], "shop_beta")
        with self.assertRaises(ForgeError):
            plan.pick_interior(mlos, "nonexistent")
        out_png = self.dir / "plan_beta.png"
        info = run("map", "info", mlo_res, "--interior", "shop_beta", "--picture", out_png, "--annotate", "--refs", self.dir, code=0)
        self.assertTrue(out_png.is_file())
        self.assertIn("annotated", info["picture"])
        self.assertEqual(info["picture"]["refs_drawn"], 1)
        room_info = run("map", "info", mlo_res, "--interior", "shop_beta", "--room", "beta_lobby", code=0)
        self.assertEqual(room_info["interior"], "shop_beta")

    def test_refs_and_atlas(self):
        self._build_server()
        r = run("map", "refs", self.dir, "--interior", "shop_alpha", code=0)
        self.assertEqual(r["total"], 1)
        self.assertEqual(r["refs"][0]["room"], "alpha_main")
        atlas_png = self.dir / "atlas.png"
        a = run("map", "atlas", self.dir, "shop", "--picture", atlas_png, code=0)
        server_hits = [p for p in a["places"] if p["kind"] == "server_mlo"]
        self.assertEqual(len(server_hits), 2)
        self.assertTrue(atlas_png.is_file())
        self.assertEqual(Path(a["picture"]), atlas_png.resolve())

    def test_ymt_conflict_detection(self):
        self.resource("resources/map_a", {}, "this_is_a_map 'yes'")
        self.resource("resources/map_b", {}, "this_is_a_map 'yes'")
        (self.dir / "resources/map_a/stream").mkdir(parents=True, exist_ok=True)
        (self.dir / "resources/map_b/stream").mkdir(parents=True, exist_ok=True)
        (self.dir / "resources/map_a/stream/mission_row.ymt").write_bytes(b"AAA")
        (self.dir / "resources/map_b/stream/mission_row.ymt").write_bytes(b"BBB")
        loaded = {n: mapcheck.load(mapcheck.files(self.dir / "resources" / n), self.dir / "resources" / n) for n in ("map_a", "map_b")}
        found = merge.conflicts(loaded)
        self.assertTrue(any(c["kind"] == "same scenario/meta (.ymt)" and c["what"] == "mission_row.ymt" for c in found), found)

    def test_auto_vanilla_merge_prompts_when_unindexed(self):
        a = self.write("a/hei_test.ymap.xml", meta.to_xml(_make_mlo_ymap("hei_test", "x")))
        b = self.write("b/hei_test.ymap.xml", meta.to_xml(_make_mlo_ymap("hei_test", "x")))
        with mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": str(self.dir / "empty_home")}):
            r = run("map", "merge", a, b, "--out", self.dir / "merged", code=2)
        self.assertIn("vanilla", r["error"].lower())


class PlacementChecks(unittest.TestCase):
    def test_portal_overlap_and_floating_warnings(self):
        portal = meta.new("CMloPortalDef", roomFrom=1, roomTo=0,
                          corners=[(4.5, 0.0, 0.0, 1.0), (5.5, 0.0, 0.0, 1.0), (5.5, 0.0, 2.2, 1.0), (4.5, 0.0, 2.2, 1.0)])
        window = meta.new("CMloPortalDef", roomFrom=1, roomTo=0,
                          corners=[(0.0, 4.0, 1.0, 1.0), (0.0, 5.0, 1.0, 1.0), (0.0, 5.0, 2.2, 1.0), (0.0, 4.0, 2.2, 1.0)])
        there = [(2.0, 2.0, 0.0), (8.0, 7.0, 2.0)]  # the second floated before anybody touched it
        mlo = _make_mlo_ytyp("test_mlo", "main", entities=[_entity("prop_off_chair_01", p) for p in there], portals=[portal, window])["archetypes"][0]
        ground = [((0.0, 0.0, 0.0), (10.0, 0.0, 0.0), (10.0, 8.0, 0.0)),
                  ((0.0, 0.0, 0.0), (10.0, 8.0, 0.0), (0.0, 8.0, 0.0))]
        wall = [((0.0, 0.0, 0.0), (0.0, 8.0, 0.0), (0.0, 8.0, 3.0)), ((0.0, 0.0, 0.0), (0.0, 8.0, 3.0), (0.0, 0.0, 3.0))]
        ground += [tuple((x, y, 3.0) for x, y, _ in t) for t in ground]
        work = edit.Work(mlo, None, {}, ground, wall)
        fake_dims = {"lo": (-0.4, -0.4, 0.0), "hi": (0.4, 0.4, 1.0), "kind": "prop", "lod": 40}
        with mock.patch.object(edit.build, "dims", return_value=fake_dims):
            for at in ((5.0, 0.0, 0.0), (2.05, 2.05, 0.0), (7.0, 5.0, 1.5),  # in the doorway, in object 0, in the air
                       (0.45, 4.5, 1.2), (4.0, 6.0, 1.95), (2.0, 2.0, 1.0)):  # on the wall before the window, under the ceiling, on top of object 0
                work.add({"do": "add", "model": "prop_off_chair_01", "at": list(at), "room": 1}, "t")
            work.move({"do": "move", "object": 1, "by": [0, 0.1, 0]}, "t")
            work.add({"do": "add", "model": "prop_off_chair_01", "at": [2.0, 2.0, 0.0], "room": 1, "set": "party"}, "t")
            warns = work.placement_warnings()
        self.assertEqual(["object 2 (prop_off_chair_01) blocks portal 0: 0.1 m stay free beside it",
                          "object 3 (prop_off_chair_01) overlaps object 0 (prop_off_chair_01)",
                          "object 4 (prop_off_chair_01) floats 1.50 m above what is below it",
                          "prop_off_chair_01 of the set party overlaps object 0 (prop_off_chair_01)",
                          "prop_off_chair_01 of the set party overlaps object 3 (prop_off_chair_01)"], warns)


@needs("sim")
class ProfilesAndScriptsOnly(Temp):
    def test_scripts_only_and_fivemforge_profile(self):
        self.write("server.cfg", "ensure core_a\nensure map_only\nensure locked_res\n")
        self.write(".fivemforge.json", json.dumps({"scripts_only": True, "skip": ["skip_me"]}))
        self.resource("resources/core_a", {"server.lua": "print('core_a up')\n"})
        self.resource("resources/map_only", {"stream/x.ymap": "X"}, "this_is_a_map 'yes'")
        self.resource("resources/locked_res", {"server.lua": "print('nope')\n"})
        (self.dir / "resources/locked_res/.fxap").write_bytes(b"FXAP")
        self.resource("resources/skip_me", {"server.lua": "print('skip')\n"})
        r = run("boot", self.dir, "--players", 0, "--seconds", 1, code=0)
        names = [x["resource"] for x in r["resources"]]
        self.assertIn("core_a", names)
        self.assertNotIn("map_only", names)
        self.assertNotIn("locked_res", names)
        self.assertNotIn("skip_me", names)
        self.assertIn("skipped_resources", r)


if __name__ == "__main__":
    unittest.main()

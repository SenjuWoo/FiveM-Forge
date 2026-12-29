"""Map and world lookups: which places a script names, which room they are in, which copy of an interior is meant, what counts as a building."""
import math
import sys
import unittest
from unittest import mock

from support import ROOT, Temp, run

sys.path.insert(0, str(ROOT / "src"))
from test_world_vision import _entity, _make_mlo_ymap, _make_mlo_ytyp  # noqa: E402

from fivemforge import pictures, place, place_view, vanilla  # noqa: E402
from fivemforge.maps import edit, geo, meta, refs, view  # noqa: E402
from fivemforge.util import ForgeError  # noqa: E402

FLAT = (0.0, 0.0, 0.0, 1.0)


class PlacesInScripts(Temp):
    def places(self, text: str, name="a.lua") -> list:
        path = self.write(name, text)
        return [(h["line"], *h["pos"]) for h in refs._extract_file(path, "r", self.dir)]

    def test_every_way_to_write_a_place(self):
        self.assertEqual(
            [(1, 103.0, 202.0, 31.0), (2, 104.5, 202.5, 31.0), (3, 105.0, 203.0, None), (4, 441.12, -981.13, 30.68), (5, 107.25, 205.5, 30.1)],
            self.places("a = vector3(103.0, 202.0, 31.0)\nb = vec4(104.5, 202.5, 31.0, 90.0)\nc = vec2(105.0, 203.0)\n"
                        "e = { 441.12, -981.13, 30.68, 90.0 }\nSetEntityCoords(ped, 107.25, 205.5, 30.1)\n"))

    def test_a_table_over_several_lines_counts_at_its_first(self):
        self.assertEqual([(2, 106.0, 204.0, 30.0)], self.places("\nd = {\n  x = 106.0,\n  ['y'] = 204.0,\n  z = 30.0 }\n"))

    def test_javascript_and_json(self):
        self.assertEqual([(2, 103.0, 202.0, 31.0)], self.places("// new Vector3(9.0, 90.0, 9.0)\nconst a = new Vector3(103.0, 202.0, 31.0)\n", "a.js"))
        self.assertEqual([(1, 103.5, 202.5, 31.5)], self.places('{"at": {"x": 103.5, "y": 202.5, "z": 31.5}}', "a.json"))

    def test_what_is_no_place(self):
        self.assertEqual([], self.places(
            "-- vector3(103.0, 202.0, 31.0)\n--[[ vector3(103.0, 202.0, 31.0)\n vector3(103.0, 202.0, 31.0) ]]\nlocal ui = vector3(0.2, 0.5, 0.0)\n"
            "size = vec3(20.0, 30.0, 4.0)\nrotation = vector3(0.0, 0.0, 90.0)\nDrawMarker(1, 0.0, 180.0, 0.0)\nfar = vector3(90000.0, 1.0, 2.0)\n"))

    def test_dashes_inside_a_string_are_no_comment(self):
        self.assertEqual([(1, 103.0, 202.0, 31.0)], self.places('t("-- no comment", vector3(103.0, 202.0, 31.0))\n'))


class Rooms(unittest.TestCase):
    BANK = {"interior": "bank", "resource": "maps", "origin": (100.0, 200.0, 30.0), "q_inv": FLAT, "box": ((100, 200, 30), (120, 220, 34)),
            "rooms": [(1, "hall", (0, 0, 0), (20, 20, 4)), (2, "vault", (5, 5, 0), (8, 8, 3))]}

    def test_the_smallest_room_around_a_place(self):
        self.assertEqual("vault", refs._match_interior({"pos": [106.0, 206.0, 31.0]}, [self.BANK])["room"])
        self.assertEqual("hall", refs._match_interior({"pos": [102.0, 202.0, 31.0]}, [self.BANK])["room"])

    def test_beside_a_room_says_so(self):
        got = refs._match_interior({"pos": [99.0, 202.0, 31.0]}, [self.BANK])
        self.assertEqual(("hall", 1.0), (got["room"], got["beside_the_room_m"]))
        self.assertIsNone(refs._match_interior({"pos": [90.0, 202.0, 31.0]}, [self.BANK]))

    def test_without_a_height(self):
        self.assertEqual([6.0, 6.0, None], refs._match_interior({"pos": [106.0, 206.0, None]}, [self.BANK])["local"])


class RefsCommand(Temp):
    def setUp(self):
        super().setUp()
        self.resource("resources/shops", {
            "stream/shop.ytyp.xml": meta.to_xml(_make_mlo_ytyp("shop", "hall", entities=[_entity("prop_off_chair_01")])),
            "stream/shop_milo.ymap.xml": meta.to_xml(_make_mlo_ymap("shop_milo", "shop"))}, "this_is_a_map 'yes'")
        self.resource("resources/jobs", {"config.lua": "a = vector3(103.0, 202.0, 31.0)\nb = vector3(900.0, 900.0, 31.0)\n"})
        (self.dir / "resources/jobs/locked.lua").write_bytes(b"FXAP" + bytes(40))

    def test_filters(self):
        self.assertEqual(2, run("map", "refs", self.dir, code=0)["total"])
        self.assertEqual(1, run("map", "refs", self.dir, "--near", 100, 200, code=0)["total"])
        self.assertEqual(1, run("map", "refs", self.dir, "--interior", "shop", "--resource", "jobs", code=0)["total"])

    def test_locked_scripts_are_named(self):
        self.assertIn("locked.lua", str(run("map", "refs", self.dir, code=0)["unread"]))

    def test_wrong_input_is_said(self):
        for args, word in ((("--near", 100), "--near"), (("--resource", "nothing"), "nothing"), (("--interior", "nothing"), "nothing")):
            self.assertIn(word, run("map", "refs", self.dir, *args, code=2)["error"])

    def test_options_that_need_a_picture(self):
        for extra in (["--annotate"], ["--refs", self.dir]):
            self.assertFalse(run("map", "info", self.dir / "resources/shops", *extra, code=2)["ok"])

    def test_a_picture_of_somebody_else_stays(self):
        shops, mine = self.dir / "resources/shops", self.write("plan.png", "my own picture")
        run("map", "info", shops, "--picture", mine, code=2)
        self.assertEqual("my own picture", mine.read_text())
        run("map", "info", shops, "--picture", mine, "--force", code=0)
        self.assertEqual(b"\x89PNG", mine.read_bytes()[:4])
        run("map", "info", shops, "--picture", mine, code=0)  # its own is written again without asking


class Views(Temp):
    MLO = _make_mlo_ytyp("shop", "front_hall")["archetypes"][0]

    def test_the_copy_next_to_the_camera(self):
        maps = {n: _make_mlo_ymap(n, "shop", at) for n, at in (("a", (0.0, 0.0, 0.0)), ("b", (900.0, 0.0, 0.0)))}
        self.assertEqual((0.0, 0.0, 0.0), view.standing(maps, self.MLO)[0]["position"])
        e, copies = view.standing(maps, self.MLO, (890.0, 5.0, 0.0))
        self.assertEqual(((900.0, 0.0, 0.0), 2), (e["position"], copies))
        self.assertEqual((None, 0), view.standing({}, self.MLO, (1, 2, 3)))

    def test_rooms_by_number_name_and_part(self):
        for asked in ("1", "FRONT_HALL", "hall"):
            self.assertEqual(["front_hall"], [r["name"] for r in view.pick_rooms(self.MLO, asked)])
        with self.assertRaises(ForgeError):
            view.pick_rooms(self.MLO, "kitchen")

    def test_a_stand_in_grows_with_the_scale(self):
        box = {"a": [(-1, -1, -1), (1, 1, 1)]}
        self.assertEqual([], view.around((3.0, 0, 0), [("a", (0, 0, 0), FLAT, 1.0, 1.0)], box))
        self.assertEqual([0], view.around((3.0, 0, 0), [("a", (0, 0, 0), FLAT, 4.0, 1.0)], box))

    def test_options_that_fight(self):
        for more in ({"look": (1, 2, 3)}, {"camera": (1, 2, 3), "portal": 0}, {"portal": 0, "object_id": 1}):
            with self.assertRaises(ForgeError):
                view.render(self.dir, self.dir / "out", **more)

    def test_a_folder_of_pictures(self):
        self.write("out/top.png", "mine")
        with self.assertRaises(ForgeError):
            pictures.folder(self.dir / "out", ["top"])
        pictures.folder(self.dir / "out", ["top"], force=True)
        pictures.folder(self.dir / "out", ["other"])
        with self.assertRaises(ForgeError):
            pictures.folder(self.dir / "one.png", ["top"])


class Buildings(unittest.TestCase):
    def test_what_a_person_calls_a_building(self):
        for name in ("hw1_23_build1", "dt1_10_policestation", "cs1_02_shop_01", "sm_10_tower"):
            self.assertTrue(place.house(name, "prop", (20, 15, 9)), name)
        for name in ("sm_10_furhedge03", "hw1_23_road_02", "dt1_19_shadow", "cs1_02_ground", "dt1_03_emissive", "prop_container_01a", "ch2_04_weed_02"):
            self.assertFalse(place.house(name, "prop", (20, 15, 9)), name)
        self.assertFalse(place.house("dt1_10_shop", "prop", (3, 3, 9)))
        self.assertTrue(place.house("anything", "interior", None))

    def spot(self, surfaces, box, level=30.0):
        d = {"name": "dt1_shop", "kind": "prop", "lo": (-10, -10, 0), "hi": (10, 10, box[1][2] - box[0][2])}
        with mock.patch.object(place, "_placed", return_value=[(None, None, {}, d, None, box)]), \
                mock.patch.object(place, "solid", return_value=([{"z": z} for z in surfaces], [])), \
                mock.patch.object(place, "level_around", return_value=level), \
                mock.patch.object(place, "objects", return_value=[]), mock.patch.object(place, "far_models"):
            return place.at(0.0, 0.0)

    def test_the_ground_under_a_roof(self):
        box = ((-10, -10, 29.0), (10, 10, 41.0))
        got = self.spot([41.0, 30.0, 12.0], box)
        self.assertEqual((30.0, 41.0), (got["ground"], got["roof"]))
        got = self.spot([41.0], box)  # no floor of its own: the foot of the building
        self.assertEqual((30.0, 41.0), (got["ground"], got["roof"]))  # which stands a metre deep in the ground around it
        got = self.spot([41.0], box, None)
        self.assertEqual(29.0, got["ground"])
        got = self.spot([33.0], box, 32.0)  # a yard within the outline of a house on a slope
        self.assertEqual(33.0, got["ground"])
        self.assertNotIn("roof", got)
        got = self.spot([30.0], ((50, 50, 29.0), (60, 60, 41.0)))
        self.assertEqual(30.0, got["ground"])
        self.assertNotIn("roof", got)

    def test_a_room_in_the_sky_is_no_ground(self):
        d = {"name": "milo_replay", "kind": "interior", "lo": (-26, -26, 0), "hi": (26, 26, 5)}
        with mock.patch.object(place, "_placed", return_value=[(None, None, {}, d, None, ((-26, -26, 498.0), (26, 26, 503.0)))]):
            self.assertEqual((70.16, None), place.street(0.0, 0.0, [{"z": 499.06}, {"z": 70.16}]))
            self.assertEqual((499.06, None), place.street(0.0, 0.0, [{"z": 499.06}]))

    def test_a_hash_that_is_none(self):
        with self.assertRaises(ForgeError):
            place_view._named("0xzz")

    @unittest.skipUnless(vanilla.ready(), "needs the game index")
    def test_a_weapon_by_its_script_name(self):
        self.assertEqual("w_pi_pistol", place_view._resolve_weapon_model("WEAPON_PISTOL").lower())


class Textures(Temp):
    def test_the_dictionary_that_holds_most_comes_first_and_none_twice(self):
        self.write("m/x.ydr.xml", "".join(f'<Item name="DiffuseSampler" type="Texture">\n<Name>{n}</Name></Item>' for n in ("a", "b", "c", "have")))
        self.write("t/x/have.dds", "")
        holds = {"a": ["small", "big"], "b": ["big"], "c": ["other"]}
        with mock.patch.object(vanilla, "dictionaries_with", side_effect=lambda n: holds[n]), \
                mock.patch.object(place, "extract", side_effect=lambda kind, names: {n: n for n in names}):
            self.assertEqual(["big", "other"], place.more_books(self.dir / "m", self.dir / "t"))


class Doorways(unittest.TestCase):
    def test_the_free_width_is_measured_along_the_opening(self):
        q = geo.from_euler(0, 0, 45.0)
        corners = [(*geo.rotate(q, p), 1.0) for p in ((0, 0, 0), (1.2, 0, 0), (1.2, 0, 2.2), (0, 0, 2.2))]
        mlo = _make_mlo_ytyp("x", portals=[meta.new("CMloPortalDef", roomFrom=1, roomTo=0, corners=corners)])["archetypes"][0]
        work, c = edit.Work(mlo, None, {}, []), 0.6 * math.cos(math.pi / 4)
        self.assertIsNotNone(work.squeezed(mlo["portals"][0], ((c - 0.3, c - 0.3, 0), (c + 0.3, c + 0.3, 1))))
        self.assertIsNone(work.squeezed(mlo["portals"][0], ((3, 3, 0), (4, 4, 1))))


if __name__ == "__main__":
    unittest.main()

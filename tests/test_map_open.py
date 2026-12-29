"""map open, cut and occluders in a small town that is drawn in town.py. What a real building does is looked at by hand: guide maps."""
import json
import math
import unittest
import xml.etree.ElementTree as ET
from typing import ClassVar
from unittest import mock

import town
from support import needs, run

from fivemforge import blend, planning, rage
from fivemforge.maps import cutmodel, geo, meta, scene, site


def places(resource, stem: str) -> list[dict]:
    return meta.load(resource / "stream" / f"{stem}.ymap")["entities"]


def seen(path) -> list:
    """Triangles of a ydr, in its own space."""
    xml = path.with_suffix(".check.xml")
    rage.to_xml(path, xml)
    return [t for t, _ in cutmodel.surfaces(ET.parse(xml).getroot())]


def hits(rows, start, way, most: float = 3.0) -> list:
    return site.Tree((t, 0) for t in rows).all(start, way, most)


class Asked(unittest.TestCase):
    """The wish in the words of somebody who does not know what an MLO is."""
    WISHES: ClassVar = {
        "map-open": ["i want people to walk into the building at vinewood without teleport", "make an abandoned building usable", "add a door to a building",
                     "ich will dass man in ein haus in der stadt reingehen kann ohne teleport", "quiero abrir un edificio cerrado", "a hidden room behind a wall",
                     "every player gets his own warehouse", "tienda en la que se puede entrar", "i want an interior inside the empty tower",
                     "cut an entrance into an existing building", "add a doorway to the pawn shop building"],
        "map-set-down": ["put my bar at coords", "my mlo should stand on the empty lot next to the road"],
        "map-house-away": ["burger shot replace the building", "tear down the house at the corner"],
        "map-cut": ["wand aufschneiden", "i need a hole in the wall of a building"],
        "map-occluders": ["walls vanish when i turn around in my interior"],
        "mlo-fix": ["the building disappears when i walk away"],
        "map-place": ["make a skatepark"]}

    def test_every_wish_finds_its_way(self):
        lost = []
        for route, texts in self.WISHES.items():
            for text in texts:
                ranked, _ = planning.rank(text)
                if not ranked or ranked[0][1]["id"] != route:
                    lost.append((text, route, [r["id"] for _, r in ranked[:3]]))
        self.assertEqual(lost, [])

    def test_the_choice_is_asked_first(self):
        self.assertIn("--instance", run("plan", "make this house enterable", code=0)["ask"][0])


@needs("rage")
class Open(town.Town):
    def test_the_plan_writes_nothing_and_says_the_next_call(self):
        r = run("map", "open", *self.front(4), code=0)
        self.assertEqual(r["building"], "ab1_02_row")
        self.assertEqual(r["wall"]["door_looks"], (180 + town.TURN) % 360)
        self.assertIn("--instance", " ".join(r["choices"]), "the other kind is always offered")
        self.assertIn("--out", r["next"])
        self.assertEqual(run("map", "open", *self.front(5.5), code=0)["goes_away"], ["prop_ab_bin"])
        self.assertEqual({p.name for p in self.dir.iterdir()}, {"game"})

    def test_a_shop_somebody_walks_into(self):
        out = self.dir / "abc_shop"
        r = run("map", "open", *self.front(5.5), "--windows", 1, "--room", "5x4", "--out", out, code=0)
        self.assertTrue(all(r["walked_through"].values()), r)
        self.assertEqual(r["read_back"], "no findings")
        stream = {p.name for p in (out / "stream").iterdir()}
        # near by, from two metres and for bullets; what hid the room; the bin before the door, in both copies of the map
        self.assertLessEqual({"ab1_02_row.ydr", "ab1_02_0.ybn", "hi@ab1_02_0.ybn", "ab1_occl_00.ymap", "ab1_02_strm_0.ymap", "hei_ab1_02_strm_0.ymap",
                              "abc_shop_milo_.ymap", "_manifest.ymf"}, stream)
        for copy in ("", "hei_"):
            self.assertNotIn("prop_ab_bin", json.dumps(places(out, f"{copy}ab1_02_strm_0")))
        self.assertTrue((out / "interior.json").is_file(), "what somebody edits next")
        self.assertEqual(run("map", "check", out, code=0)["findings"], [])
        again = run("map", "open", out, code=0)
        self.assertEqual({p.name for p in (out / "stream").iterdir()}, stream)
        self.assertTrue(all(again["walked_through"].values()))

    def test_an_interior_of_ones_own_keeps_its_description(self):
        spec = {"name": "club", "rooms": {"hall": {"at": [0, 0], "size": [5, 4]}}, "openings": [{"type": "door", "from": "hall", "to": "outside", "side": "south"}]}
        source = self.write("club.json", json.dumps(spec))
        r = run("map", "open", *self.front(4), "--interior", source, "--out", self.dir / "abc_club", code=0)
        self.assertTrue(all(r["walked_through"].values()), r)
        self.assertEqual(json.loads(source.read_text(encoding="utf-8")), spec)
        self.assertNotIn(self.dir.name, (self.dir / "abc_club" / ".mapbuild.json").read_text(encoding="utf-8"), "a shared resource says nothing about the PC")

    def test_the_ground_that_rises_towards_the_wall_stays(self):
        r = run("map", "open", *self.front(25), "--room", "5x4", "--out", self.dir / "abc_slope", code=0)
        self.assertTrue(all(r["walked_through"].values()), r)

    def test_wrong_places_get_a_way_on(self):
        self.assertIn("vanilla at 1 2", run("map", "open", 1, 2, code=2)["next"])
        self.assertIn("no place", run("map", "open", "the", "bank", code=2)["error"])
        self.assertIn("next", run("map", "open", code=2))
        self.assertIn("wall", run("map", "open", *self.front(15, -20), code=2)["error"])
        self.assertIn("too", run("map", "open", *self.front(4), "--width", 40, code=2)["fix"].lower() + " too")
        self.assertIn("map open", run("map", "open", self.dir, code=2)["error"])

    def test_a_vector_out_of_a_script_and_the_way_somebody_faced(self):
        x, y, z = self.front(4)
        r = run("map", "open", f"vector4({x}, {y}, {z}, {town.TURN})", code=0)
        self.assertEqual(r["wall"]["door_looks"], (180 + town.TURN) % 360)
        self.assertEqual(run("map", "open", f"{{ x = {x}, y = {y}, z = {z} }}", code=0)["wall"], r["wall"])

    def test_a_room_elsewhere_leaves_the_building_alone(self):
        out = self.dir / "abc_room"
        r = run("map", "open", *self.front(4), "--private", "--out", out, code=0)
        self.assertTrue(r["alone"])
        self.assertFalse({p.stem for p in (out / "stream").iterdir()} & {p.stem for p in self.game.iterdir()})
        self.assertLess(r["room_at"][2], town.ROW[2] - 3)
        self.assertIn("private = true", (out / "shared" / "interior.lua").read_text(encoding="utf-8"))
        run("map", "open", out, code=0)
        self.assertIn("map open", run("map", "mlo", out / "interior.json", "--out", out, code=2)["next"])

    def test_pictures_look_at_the_door_from_every_side(self):
        out = self.dir / "abc_shop"
        run("map", "open", *self.front(5.5), "--room", "5x4", "--out", out, code=0)
        asked = {}

        def render(name, job, **_):
            asked.update(job)
            return {"pictures": [], "blank": [], "missing_textures": []}
        with mock.patch.object(blend, "run", render), mock.patch.object(scene.place, "more_books", lambda *_: []):
            run("map", "view", out, "--world", "--out", self.dir / "pics", code=0)
        names = [c["name"] for c in asked["cameras"]]
        self.assertEqual(names, ["outside", "at_the_door", "through_the_door", "inside", "to_the_street", "far_away"])
        self.assertTrue(asked["swing"], "the door is open where one looks through it")
        drawn = [e[0] for e in asked["entities"]]
        self.assertIn("ab1_02_row", drawn)
        self.assertNotIn("prop_ab_bin", drawn, "as it is with the files of the resource, not as the game has it")


@needs("rage")
class Cut(town.Town):
    def test_a_window_and_a_passage_in_one_go(self):
        rows = [{"at": self.front(3), "width": 2, "height": 2.3}, {"at": self.front(8.5), "width": 1.2, "height": 1.0, "sill": 1.0}]
        out = self.dir / "abc_hole"
        r = run("map", "cut", self.write("holes.json", json.dumps(rows)), "--out", out, code=0)
        self.assertEqual(len(r["openings"]), 2)
        self.assertTrue(all(r["walked_through"].values()), r)
        rows = seen(out / "stream" / "ab1_02_row.ydr")
        self.assertEqual([bool(hits(rows, (x, -1, z), (0, 1, 0), 2.0)) for x, z in ((3, 1), (8.5, 1.5), (8.5, 0.5), (6, 1))], [False, False, True, True])

    def test_a_file_of_ones_own(self):
        source = self.game / "ab1_02_row.ydr"
        before = source.read_bytes()
        r = run("map", "cut", source, 6, 0, 0, "--heading", 180, "--out", self.dir / "open.ydr", code=0)
        self.assertGreater(r["cut"]["triangles"], 1)
        self.assertEqual(source.read_bytes(), before)
        self.assertFalse(hits(seen(self.dir / "open.ydr"), (6, -1, 1), (0, 1, 0), 2.0))
        self.assertIn("nothing stands", run("map", "cut", source, 500, 0, 0, "--out", self.dir / "x.ydr", code=2)["error"])
        self.assertIn("--out", run("map", "cut", source, 6, 0, 0, code=2)["next"])

    def test_wrong_lists(self):
        self.assertIn("opening 1", run("map", "cut", self.write("a.json", '[{"at": [1, 2]}]'), code=2)["error"])
        self.assertIn("did you mean", run("map", "cut", self.write("b.json", '[{"at": [1, 2, 3], "widht": 2}]'), code=2)["fix"])
        self.assertIn("4 numbers", run("map", "cut", 1, 2, 3, 4, code=2)["error"])

    def test_one_house_of_a_row_goes_near_by_and_from_afar(self):
        out = self.dir / "abc_lot"
        self.assertLess(max(run("map", "cut", *self.front(5), "--house", code=0)["house"]["size"]), 18, "one house of 12 x 9 m, not the row of 30")
        r = run("map", "cut", *self.front(5), "--house", "--out", out, code=0)
        self.assertTrue(all(r["checked"].values()), r)
        rows = seen(out / "stream" / "ab1_02_row.ydr")
        self.assertFalse(hits(rows, (5, -2, 2), (0, 1, 0), 20))
        self.assertTrue(hits(rows, (25, -2, 2), (0, 1, 0), 20), "the neighbour is part of the same model and stays")
        self.assertTrue(r["changed"]["from_afar"])
        self.assertGreater(r["changed"]["new_ground_m2"], 80)
        self.assertIn("ab1_02_far.ydd", {p.name for p in (out / "stream").iterdir()})
        self.assertEqual(run("map", "check", out, code=0)["findings"], [])

    def test_no_house_there(self):
        self.assertIn("no house", run("map", "cut", *self.front(15, -30), "--house", code=2)["error"])

    def test_what_hides_things_at_a_place(self):
        r = run("map", "occluders", *self.front(6, 3), code=0)
        self.assertEqual((r["found"], r["occluders"][0]["ymap"]), (1, "ab1_occl_00"))
        out = self.dir / "abc_clear"
        r = run("map", "occluders", *self.front(6, 3), "--radius", 3, "--out", out, code=0)
        self.assertNotIn("wrong", r)
        shop = self.dir / "abc_shop"
        run("map", "open", *self.front(4), "--room", "5x4", "--out", shop, code=0)
        self.assertEqual(run("map", "occluders", shop, code=0)["found"], 0, "it streams the map without them itself")
        self.assertTrue(run("map", "occluders", shop, "--out", self.dir / "abc_no", code=0)["nothing_written"])
        (shop / "stream" / "ab1_occl_00.ymap").unlink()
        self.assertEqual(run("map", "occluders", shop, code=0)["found"], 1)
        self.assertEqual(run("map", "occluders", *self.front(15, -30), code=0)["found"], 0)


@needs("rage")
class Place(town.Town):
    KIOSK: ClassVar = {"name": "kiosk", "rooms": {"main": {"at": [0, 0], "size": [5, 4]}}, "openings": [{"type": "door", "from": "main", "to": "outside", "side": "south"}]}

    def setUp(self):
        super().setUp()
        self.kiosk = self.write("kiosk.json", json.dumps(self.KIOSK))

    def test_on_free_ground_with_the_door_where_it_was_asked(self):
        out = self.dir / "abc_kiosk"
        r = run("map", "place", self.kiosk, *self.front(15, -20), "--heading", 70, "--out", out, code=0)
        self.assertTrue(all(r["checked"].values()), r)
        self.assertAlmostEqual(r["door"]["looks"], 70, places=1)
        self.assertAlmostEqual(r["at"][2], town.ROW[2], delta=0.05)
        middle = self.front(15, -20)
        self.assertLess(math.dist(r["door"]["at"][:2], middle[:2]), 2.5)
        self.assertEqual(run("map", "place", out, code=0)["at"], r["at"])

    def test_the_same_interior_far_away_by_key_press(self):
        out = self.dir / "abc_kiosk"
        r = run("map", "place", self.kiosk, *self.front(15, -20), "--instance", "--out", out, code=0)
        self.assertLess(r["room_at"][2], town.ROW[2] - 3)
        self.assertEqual(json.loads(self.kiosk.read_text(encoding="utf-8")), self.KIOSK)
        self.assertEqual(run("map", "check", out, code=0)["findings"], [])
        self.assertIn("--instance", " ".join(run("map", "place", self.kiosk, *self.front(15, -20), code=0)["choices"]))
        self.assertIn("interior.json", run("map", "place", "prop_ab_bin", 1, 2, 3, "--private", "--out", out, code=2)["fix"])

    def test_a_house_in_the_way_is_a_question(self):
        r = run("map", "place", self.kiosk, *self.front(6, 3), code=2)
        self.assertIn("ab1_02_row", r["error"])
        self.assertIn("map open", r["fix"])
        self.assertTrue(r["next"].endswith("--replace"))
        out = self.dir / "abc_kiosk"
        r = run("map", "place", self.kiosk, *self.front(6, 3), "--replace", "--out", out, code=0)
        self.assertTrue(all(r["checked"].values()), r)
        self.assertIn("old_house_gone", r["checked"])

    def test_a_resource_moves_and_a_model_stands(self):
        made = self.dir / "abc_far"
        run("map", "mlo", self.write("far.json", json.dumps(self.KIOSK | {"at": [0, 0, 500]})), "--out", made, code=0)
        out = self.dir / "abc_here"
        r = run("map", "place", made, *self.front(15, -20), "--heading", 0, "--out", out, code=0)
        self.assertTrue(all(r["checked"].values()), r)
        self.assertAlmostEqual(r["at"][2], town.ROW[2], delta=0.05)
        r = run("map", "place", "prop_ab_bin", *self.front(15, -20), "--out", self.dir / "abc_bin", code=0)
        self.assertAlmostEqual(r["at"][2], town.ROW[2], delta=0.01)
        [row] = places(self.dir / "abc_bin", "abc_bin")
        self.assertEqual(meta.name_hash(row["archetypeName"]), meta.name_hash("prop_ab_bin"))

    def test_wrong_things(self):
        self.assertIn("close: prop_ab_bin", run("map", "place", "prop_ab_bim", 1, 2, 3, code=2)["fix"])
        self.assertIn("no rooms", run("map", "place", self.write("x.json", "{}"), 1, 2, 3, code=2)["error"])
        self.assertIn("what and where", run("map", "place", self.kiosk, code=2)["error"])
        self.assertIn("no ground", run("map", "place", self.kiosk, *self.front(15, -20, 60), code=2)["error"])


@needs("rage")
class Rules(town.Town):
    """What `map check` finds in the files of others, and what it must not say about good ones."""

    def open(self):
        out = self.dir / "abc_shop"
        run("map", "open", *self.front(4), "--room", "5x4", "--out", out, code=0)
        return out

    def rules(self, path) -> set:
        return {f["rule"] for f in run("map", "check", path)["findings"]}

    def test_every_forgotten_file_is_named(self):
        out = self.open()
        self.assertEqual(self.rules(out), set())
        for file, rule in (("hi@ab1_02_0.ybn", "COL-HI"), ("ab1_occl_00.ymap", "MAP-OCCLUDER")):
            with self.subTest(rule):
                kept = out / "stream" / file
                data = kept.read_bytes()
                kept.unlink()
                found = self.rules(out)
                kept.write_bytes(data)
                self.assertEqual(found, {rule})
        for f in ("ab1_02_0.ybn", "hi@ab1_02_0.ybn"):
            (out / "stream" / f).unlink()
        self.assertIn("COL-DOOR", self.rules(out))

    def test_a_house_taken_away_without_its_far_model(self):
        m = meta.load(self.game / "ab1_02_strm_0.ymap")
        m["entities"] = [e for e in m["entities"] if meta.name_hash(e["archetypeName"]) != meta.name_hash("ab1_02_row")]
        for copy in ("", "hei_"):
            self.write(f"abc_gone/stream/{copy}ab1_02_strm_0.ymap.xml", meta.to_xml(m | {"name": f"{copy}ab1_02_strm_0", "parent": f"{copy}ab1_02"}))
        found = run("map", "check", self.dir / "abc_gone")["findings"]
        self.assertEqual({f["rule"] for f in found}, {"MAP-FAR"})
        self.assertIn("in ab1_02.ymap", found[0]["message"], "the map above is named, though the file holds only its number")

    def test_a_room_with_too_much_in_it(self):
        out = self.open()
        path = out / "stream" / "abc_shop.ytyp"
        m = meta.load(path)
        [mlo] = [a for a in m["archetypes"] if a["_type"] == "CMloArchetypeDef"]
        room, lamp = mlo["rooms"][1], mlo["entities"][mlo["rooms"][1]["attachedObjects"][-1]]
        for i in range(120):
            room["attachedObjects"].append(len(mlo["entities"]))
            mlo["entities"].append(lamp | {"guid": 9000 + i})
        xml = self.write("abc_shop.ytyp.xml", meta.to_xml(m))
        rage.to_bin(xml, path)
        [found] = [f for f in run("map", "check", out)["findings"] if f["rule"] == "MLO-ROOMBUDGET"]
        self.assertIn("objects", found["message"])

    def test_a_wall_that_is_missing(self):
        out = self.open()
        path = out / "stream" / "abc_shop_main.ydr"
        xml = self.dir / "abc_shop_main.ydr.xml"
        rage.to_xml(path, xml)
        root = ET.parse(xml).getroot()
        far = max(p[1] for t, _ in cutmodel.surfaces(root) for p in t)
        cutmodel.drop(root, lambda t: min(p[1] for p in t) > far - 0.4 and geo.length(geo.normal(t)) > 0.2)
        xml.write_text('<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode"), encoding="utf-8")
        rage.to_bin(xml, path)
        self.assertIn("MLO-GAP", self.rules(out))


if __name__ == "__main__":
    unittest.main()

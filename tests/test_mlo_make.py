"""Furnished rooms by name, imported models, the larger edits, sound, weight and water of interiors."""
import copy
import json
import math
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from support import needs, run
from test_mapedit import Edit

from fivemforge.maps import brought, furnish, interior, meta, occluders, ready, view, water
from fivemforge.maps import surfaces as surf
from fivemforge.maps.do import budget
from fivemforge.util import ForgeError


class Ready(unittest.TestCase):
    """Descriptions only: nothing is converted, so every room and building is tried."""

    def names(self):
        for kind in furnish.table("kinds"):
            yield kind + "_room" * (kind in furnish.table("houses"))
        yield from furnish.table("houses")

    def test_every_room_and_building_is_furnished(self):
        for name in self.names():
            with self.subTest(name):
                spec = ready.describe(name)
                said = furnish.expand(spec)
                self.assertTrue(said)
                interior.parse(spec, Path("."), "abc_try")
                for room, r in spec["rooms"].items():
                    if r.get("kind"):
                        self.assertTrue(r.get("objects") or r.get("blocks") or r.get("lights"), room)

    def test_every_style_fits_a_bar(self):
        for style in furnish.table("styles"):
            with self.subTest(style):
                spec = ready.describe("bar", style=style)
                furnish.expand(spec)
                interior.parse(spec, Path("."), "abc_try")

    def test_the_same_name_gives_the_same_room(self):
        one, two, other = (ready.describe("office", name=n) for n in ("abc_one", "abc_one", "abc_two"))
        for spec in (one, two, other):
            furnish.expand(spec)
        self.assertEqual(one, two)
        self.assertNotEqual(one["rooms"], other["rooms"])

    def test_doorways_stay_free(self):
        for name in ("bar", "shop", "office", "ward", "living_room", "garage"):
            spec = ready.describe(name)
            door = next(o for o in spec["openings"] if "door" in o["type"])
            room = next(iter(spec["rooms"].values()))
            middle = door.get("at", room["size"][0] / 2)
            furnish.expand(spec)
            for o in room["objects"]:
                if len(o["at"]) == 2 or o["at"][2] < 1.0:
                    self.assertGreater(math.dist(o["at"][:2], (middle, 0.3)), 0.35, (name, o))

    def test_words_of_other_languages_and_wrong_ones(self):
        self.assertEqual(ready.find("krankenhaus")[1], "hospital")
        self.assertEqual(ready.find("police station")[1], "police_station")
        with self.assertRaises(ForgeError) as e:
            ready.find("spaceship_bridge_xy")
        self.assertIn("map kinds", (e.exception.next or "") + e.exception.fix)
        with self.assertRaises(ForgeError):
            ready.describe("bar", style="nope")

    def test_a_room_that_is_too_small_says_what_is_missing(self):
        spec = {"name": "abc_small", "at": [0, 0, 30], "rooms": {"den": {"kind": "bar", "at": [0, 0], "size": [3, 2.5]}},
                "openings": [{"type": "door", "from": "den", "to": "outside", "side": "south"}]}
        self.assertTrue(furnish.expand(spec)["den"]["no_place_for"])

    def test_an_unknown_kind_in_a_description(self):
        with self.assertRaises(ForgeError):
            furnish.expand({"name": "a", "at": [0, 0, 30], "rooms": {"den": {"kind": "barr", "at": [0, 0], "size": [6, 5]}}, "openings": []})

    def test_kinds_command(self):
        r = run("map", "kinds", code=0)
        self.assertGreaterEqual(len(r["rooms"]), 40)
        self.assertIn("hospital", r["buildings"])
        self.assertIn("next", run("map", "kinds", "bar", code=0))
        run("map", "kinds", "zzzz", code=2)

    def test_wear_makes_a_look_of_its_own(self):
        new, old = (surf.surface(f"plaster #ffffff{w}", "abc") for w in ("", " worn"))
        self.assertNotEqual(new.key, old.key)
        with self.assertRaises(ForgeError):
            surf.surface("plaster #ffffff shiny", "abc")


class Brought(unittest.TestCase):
    def test_materials_say_how_they_sound(self):
        self.assertEqual([brought.sound(m) for m in ("Oak_Parquet", "rote_ziegel", "Material.001")],
                         [("WOOD_SOLID_MEDIUM", True), ("BRICK", True), ("PLASTER_SOLID", False)])

    def test_a_file_that_is_no_model(self):
        r = run("map", "mlo", "--from", "nothing_here.glb", code=2)
        self.assertIn("nothing_here.glb", r["error"])


@needs("blender", "rage")
class FromAModel(unittest.TestCase):
    """Two rooms of plain boxes: a doorway between them, a doorway and a window with glass to the street."""
    BOXES = [("floor", (0, 0, -.2), (8, 5, 0)), ("ceiling", (0, 0, 2.8), (8, 5, 3)), ("wall", (0, 4.8, 0), (8, 5, 2.8)), ("wall", (0, 0, 0), (.2, 5, 2.8)),
             ("wall", (7.8, 0, 0), (8, 5, 2.8)), ("wall", (0, 0, 0), (1, .2, 2.8)), ("wall", (1, 0, 2.1), (2, .2, 2.8)), ("wall", (2, 0, 0), (5.5, .2, 2.8)),
             ("wall", (5.5, 0, 0), (7, .2, .9)), ("wall", (5.5, 0, 2), (7, .2, 2.8)), ("wall", (7, 0, 0), (8, .2, 2.8)), ("glass", (5.5, .08, .9), (7, .12, 2)),
             ("wall", (3.9, .2, 0), (4.1, 2, 2.8)), ("wall", (3.9, 2, 2.1), (4.1, 3, 2.8)), ("wall", (3.9, 3, 0), (4.1, 4.8, 2.8))]

    def test_rooms_openings_and_an_interior(self):
        folder = Path(tempfile.mkdtemp(prefix="forge-test-"))
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        rows, n = [], 0
        for name, a, b in self.BOXES:
            rows.append(f"o {name}_{n}\nusemtl {name}")
            # y is up in an .obj
            rows += [f"v {x} {z} {-y}" for z in (a[2], b[2]) for x, y in ((a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1]))]
            rows += ["f " + " ".join(str(n + i) for i in f) for f in ((4, 3, 2, 1), (5, 6, 7, 8), (1, 2, 6, 5), (2, 3, 7, 6), (3, 4, 8, 7), (4, 1, 5, 8))]
            n += 8
        (folder / "two.obj").write_text("\n".join(rows), "utf-8")
        r = run("map", "mlo", "--from", folder / "two.obj", code=0)
        self.assertIn("nothing_written", r)
        self.assertEqual(len(r["rooms"]), 2, r)
        self.assertEqual(sorted(o.split(": ")[1].split()[0] for o in r["openings"]), ["doorway", "doorway", "window"], r["openings"])
        made = run("map", "mlo", "--from", folder / "two.obj", "--out", folder / "abc_two", code=0)
        self.assertEqual(made["read_back"], "no findings", made["read_back"])
        self.assertEqual(made["portals"], 3)


class Drawing(unittest.TestCase):
    def test_goes_on_after_blender_died(self):
        out = Path(tempfile.mkdtemp(prefix="forge-test-"))
        self.addCleanup(shutil.rmtree, out, ignore_errors=True)
        calls = []

        def die(script, job):
            calls.append(job["have"])
            if len(calls) == 3:
                return {"pictures": []}
            for k in range(2):
                (out / f"room_{len(calls)}{k}.png").write_bytes(b"x")
                time.sleep(0.02)
            raise ForgeError("map_render.py: it ended without a result, exit code 11", "")
        with mock.patch.object(view.blend, "run", die):
            self.assertEqual(view._drawn(out, {}), {"pictures": []})
        self.assertEqual(calls, [[], ["room_10"], ["room_10", "room_11", "room_20"]])

    def test_gives_up_when_nothing_new_comes(self):
        out = Path(tempfile.mkdtemp(prefix="forge-test-"))
        self.addCleanup(shutil.rmtree, out, ignore_errors=True)
        with mock.patch.object(view.blend, "run", side_effect=ForgeError("it ended without a result", "")) as run_, self.assertRaises(ForgeError):
            view._drawn(out, {})
        self.assertEqual(run_.call_count, 2)


class Water(unittest.TestCase):
    GAME = ("<WaterData>\n  <WaterQuads>\n    <Item>\n      <minX value=\"0\" />\n      <maxX value=\"50\" />\n      <minY value=\"0\" />\n      <maxY value=\"50\" />\n"
            "      <z value=\"3\" />\n    </Item>\n  </WaterQuads>\n  <CalmingQuads>\n  </CalmingQuads>\n  <WaveQuads>\n  </WaveQuads>\n</WaterData>\n")

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="forge-test-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_areas_are_added_to_the_list_of_the_game(self):
        with mock.patch.object(water, "of_the_game", return_value=self.GAME):
            first = water.make(self.dir / "w", [{"at": [100.4, 20, 30], "size": [4, 3]}])
            second = water.make(self.dir / "w", [{"at": [10, 10, 31.5], "size": [4, 3]}])
        self.assertEqual(first["areas"][0]["west_east"], [98, 103])   # whole metres, never smaller
        self.assertEqual(len(second["areas"]), 2)
        self.assertIn("height 3", second["notes"][0])
        text = (self.dir / "w" / "water.xml").read_text("utf-8")
        self.assertEqual(text.count("<Item>"), 5)
        self.assertIn('<z value="31.5" />', text)
        self.assertIn("LoadWaterFromPath", (self.dir / "w" / "client.lua").read_text("utf-8"))

    def test_wrong_input(self):
        run("map", "water", "1", "2", code=2)
        run("map", "water", "1", "2", "3", "--pool", "big", "--out", self.dir / "w", code=2)
        for bad in ({"at": [1, 2], "size": [3, 3]}, {"at": [1, 2, float("nan")], "size": [3, 3]}, {"at": [9999, 2, 3], "size": [3, 3]}, {"at": [1, 2, 3], "size": [0, 3]}):
            with self.assertRaises(ForgeError):
                water.area(bad, "x")
        (self.dir / "mine").mkdir()
        (self.dir / "mine" / "fxmanifest.lua").write_text("game 'gta5'", "utf-8")
        with self.assertRaises(ForgeError):
            water.make(self.dir / "mine", [{"at": [1, 2, 3], "size": [3, 3]}])


@needs("rage")
class Rework(Edit):
    """The larger changes of `map edit`, read back from the game's files."""

    def test_portals(self):
        a = self.before[0]
        r = self.edit({"do": "flip_portal", "portal": 1}, code=1)    # it was right before, and the check says so
        self.assertEqual([f["rule"] for f in r["new_findings"]], ["MLO-PORTAL"])
        _, b, _, _ = self.edit({"do": "flip_portal", "portal": 1}, {"do": "flip_portal", "portal": 1}, {"do": "move_portal", "portal": 2, "by": [0.1, 0, 0]})
        self.assertEqual(b["portals"][1]["corners"], a["portals"][1]["corners"])
        self.assertAlmostEqual(b["portals"][2]["corners"][0][0] - a["portals"][2]["corners"][0][0], 0.1, places=3)
        self.edit({"do": "flip_portal", "portal": 99}, code=2)
        self.edit({"do": "move_portal", "portal": 1}, code=2)

    def test_the_only_way_into_a_room_stays(self):
        a = self.before[0]
        ways = {}
        for n, p in enumerate(a["portals"]):
            for i in (p["roomFrom"], p["roomTo"]):
                ways.setdefault(i, []).append(n)
        room, only = next(((i, w[0]) for i, w in ways.items() if i and len(w) == 1), (None, None))
        if room is not None:
            r = self.edit({"do": "remove_portal", "portal": only}, code=2)
            self.assertIn("only way", r["error"])
        several = next(w for i, w in ways.items() if i and len(w) > 1)
        n = next(k for k in several if not a["portals"][k]["attachedObjects"])
        _, b, _, _ = self.edit({"do": "remove_portal", "portal": n, "even_if_closed": True})
        self.assertEqual(len(b["portals"]), len(a["portals"]) - 1)
        for i, x in enumerate(b["rooms"]):
            self.assertEqual(x["portalCount"], sum((p["roomFrom"] == i) + (p["roomTo"] == i) for p in b["portals"]))

    def test_rooms_and_a_lamp(self):
        a = self.before[0]
        name = a["rooms"][1]["name"]
        r, b, _, files = self.edit({"do": "rename_room", "room": name, "name": "den"}, {"do": "light", "room": "den", "at": [2, 2], "fixture": "bulb", "colour": "#ff8800"})
        self.assertEqual(b["rooms"][1]["name"], "den")
        lamp = r["changes"][1]["model"]
        self.assertIn(f"stream/{lamp}.ydr", r["files"])
        self.assertEqual(r["new_findings"], "none")
        self.assertIn(meta.name_hash(lamp), [meta.name_hash(b["entities"][i]["archetypeName"]) for i in b["rooms"][1]["attachedObjects"]])
        self.edit({"do": "rename_room", "room": name, "name": a["rooms"][2]["name"]}, code=2)
        self.edit({"do": "remove_room", "room": name}, code=2)

    def test_remove_room_joins_it_with_another(self):
        a = self.before[0]
        one, two = a["rooms"][1]["name"], a["rooms"][2]["name"]
        r, b, _, _ = self.edit({"do": "remove_room", "room": two, "into": one})
        self.assertEqual(len(b["rooms"]), len(a["rooms"]) - 1)
        self.assertEqual({p["roomFrom"] for p in b["portals"]} | {p["roomTo"] for p in b["portals"]} | set(range(len(b["rooms"]))), set(range(len(b["rooms"]))))
        self.assertEqual(r["new_findings"], "none")     # the floors carry the new numbers
        self.assertIn("stream/abc_house.ybn", r["files"])

    def test_occluder(self):
        r, _, y, _ = self.edit({"do": "occluder", "between": [[100, 200, 30], [106, 201, 34]], "heading": 30})
        centre, half, _ = occluders.frame(y["boxOccluders"][-1])
        self.assertEqual([round(2 * h, 2) for h in half], [6, 1, 4])
        self.assertAlmostEqual(centre[0], 103, places=1)
        self.edit({"do": "occluder", "between": [[0, 0, 0], [0.5, 0.5, 0.5]]}, code=2)

    def test_weight(self):
        r = run("map", "budget", self.house, code=0)
        self.assertEqual(r["interiors"][0]["whole"]["triangles"]["is"], budget.STEPS[0])
        self.assertTrue(r["interiors"][0]["rooms"])
        run("map", "budget", self.dir / "nothing", code=2)


for _name in dir(Edit):    # inherited tests run in their own module
    if _name.startswith("test_"):
        setattr(Rework, _name, None)


@needs("rage")
class Built(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="forge-test-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def test_a_lift_and_its_script(self):
        plain = {"wall": "plaster", "floor": "concrete", "ceiling": "plaster"}
        spec = {"name": "abc_lift", "at": [100, 200, 30], "materials": plain,
                "rooms": {"hall": {"at": [0, 0], "size": [5, 4]}, "lift": {"at": [5, 0], "size": [2.4, 2.6]},
                          "up": {"at": [0, 0], "size": [5, 4], "level": 1}, "lift_up": {"at": [5, 0], "size": [2.4, 2.6], "level": 1}},
                "openings": [{"type": "door", "from": "hall", "to": "outside", "side": "south"}, {"type": "lift_door", "from": "hall", "to": "lift"},
                             {"type": "lift_door", "from": "up", "to": "lift_up"}],
                "lifts": [{"Ground": "lift", "Up": "lift_up"}]}
        file = self.dir / "a.json"
        file.write_text(json.dumps(spec), "utf-8")
        r = run("map", "mlo", file, "--out", self.dir / "abc_lift", code=0)
        self.assertEqual(r["read_back"], "no findings", r["read_back"])
        self.assertIn("lifts", (self.dir / "abc_lift" / "shared" / "interior.lua").read_text("utf-8"))
        wrong = copy.deepcopy(spec)
        wrong["lifts"] = [{"Ground": "lift", "Up": "cellar"}]
        file.write_text(json.dumps(wrong), "utf-8")
        run("map", "mlo", file, "--out", self.dir / "abc_wrong", code=2)


if __name__ == "__main__":
    unittest.main()

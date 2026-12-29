"""map edit and asset script: changes to interiors and maps that exist, read back from the game's files."""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from support import needs, run
from test_maps import HOUSE, near

from fivemforge.maps import bounds, check, geo, meta


@needs("rage")
class Edit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="forge-test-"))
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        (cls.dir / "house.json").write_text(json.dumps(copy.deepcopy(HOUSE)), encoding="utf-8")
        cls.house = cls.dir / "abc_house"
        run("map", "mlo", cls.dir / "house.json", "--out", cls.house, code=0)
        cls.before = cls.read(cls.house)

    @staticmethod
    def read(folder):
        files = check.load(check.files(folder), folder)
        types = files.types["abc_house"][1]
        return next(a for a in types["archetypes"] if a["_type"] == "CMloArchetypeDef"), files.maps["abc_house_milo_"][1], files

    def edit(self, *changes, code=0, source=None, args=("--out",), **more):
        n = len(list(self.dir.glob("changes*.json")))
        file, out = self.dir / f"changes{n}.json", self.dir / f"out{n}"
        file.write_text(json.dumps({"changes": list(changes), **more}), encoding="utf-8")
        r = run("map", "edit", source or self.house, file, *([*args, out] if args else []), code=code)
        return (r, *self.read(out)) if code == 0 and args and not source else r

    def held(self, a) -> list:
        """Every object with the name of the room or portal that holds it."""
        out = []
        for kind, rows in (("room", a["rooms"]), ("portal", a["portals"])):
            out += [(a["entities"][i]["archetypeName"], kind, n) for n, r in enumerate(rows) for i in r["attachedObjects"]]
        return sorted(out)

    def test_removing_counts_every_reference_anew(self):
        a = self.before[0]
        table = next(i for i, e in enumerate(a["entities"]) if e["archetypeName"] == "prop_table_03")
        r, b, _, _ = self.edit({"do": "remove", "object": table})
        self.assertEqual(r["new_findings"], "none")
        self.assertEqual(len(b["entities"]), len(a["entities"]) - 1)
        self.assertEqual(self.held(b), [x for x in self.held(a) if x[0] != "prop_table_03"])
        self.assertTrue(any(i > table for p in a["portals"] for i in p["attachedObjects"]), "the door comes after the table, so its number moved")

    def test_add_stands_on_the_floor_and_world_is_the_world(self):
        r, b, y, _ = self.edit({"do": "add", "model": "prop_table_03", "room": "living", "at": [4, 3], "heading": 30},
                               {"do": "add", "model": "prop_bin_01a", "world": [98.0, 202.0, 30.5], "heading": 90})
        table, bin_ = b["entities"][-2:]
        self.assertTrue(near(table["position"], (4, 3, 0.4), 0.03), table["position"])
        self.assertAlmostEqual(geo.heading(geo.world(table["rotation"])), 30, places=2)
        self.assertTrue(near(bin_["position"], (2, 2, 0.5)), "the house is turned by 90 degrees")
        self.assertAlmostEqual(geo.heading(geo.world(bin_["rotation"])) % 360, 0, places=2)
        self.assertEqual([x["room"] for x in r["changes"]], ["abc_house_living"] * 2)
        rows = run("map", "info", r["out"], "--room", "living", code=0)["objects"]
        row = next(x for x in rows if x["object"] == len(b["entities"]) - 1)
        self.assertEqual((row["model"], row["world"]), ("prop_bin_01a", [98.0, 202.0, 30.5]))

    def test_move_changes_the_room(self):
        _, b, _, _ = self.edit({"do": "move", "object": "prop_table_03", "at": [8, 3, 0.4]})
        self.assertIn(("prop_table_03", "room", 2), self.held(b))
        self.assertEqual(len(self.held(b)), len(self.held(self.before[0])))

    def test_sets_light_and_place(self):
        r, b, y, _ = self.edit({"do": "set", "set": "party", "on": True, "objects": [{"model": "prop_bin_01a", "room": "hall", "at": [8, 5]}]},
                               {"do": "remove", "set": "party", "object": "prop_xmas_tree_int"}, {"do": "room", "room": "attic", "blend": 0.5},
                               {"do": "place", "world": [10, 20, 30], "heading": 0})
        self.assertEqual([(e["archetypeName"]) for e in b["entitySets"][0]["entities"]], ["prop_bin_01a"])
        self.assertEqual(b["entitySets"][0]["locations"], [2])
        e = y["entities"][0]
        self.assertEqual([meta.name_hash(x) for x in e["defaultEntitySets"]], [meta.name_hash("party")])
        self.assertEqual(b["rooms"][3]["blend"], 0.5)
        self.assertTrue(near(e["position"], (10, 20, 30)) and near(e["rotation"], (0, 0, 0, 1)))
        self.assertTrue(near(y["entitiesExtentsMin"], (10, 20, 30), 0.3), y["entitiesExtentsMin"])

    def test_an_opening_looks_the_right_way(self):
        box = [[2, -0.1, 0], [3, 0.1, 2.2]]
        for names in (("living", "outside"), ("outside", "living")):
            _, b, y, _ = self.edit({"do": "opening", "from": names[0], "to": names[1], "between": box})
            p = b["portals"][-1]
            n = geo.unit(geo.normal([c[:3] for c in p["corners"][:3]]))
            self.assertEqual((n[1], p["roomFrom"], p["roomTo"]), (-1, 1, 0), "limbo is always where it leads to")
            self.assertEqual(y["entities"][0]["numExitPortals"], self.before[1]["entities"][0]["numExitPortals"] + 1)
            self.assertEqual(b["rooms"][0]["portalCount"], self.before[0]["rooms"][0]["portalCount"] + 1)

    def test_without_out_nothing_is_written(self):
        stamp = {p: p.read_bytes() for p in self.house.rglob("*") if p.is_file()}
        r = self.edit({"do": "remove", "object": "prop_table_03"}, args=None)
        self.assertEqual((r["written"], r["would_write"]), (False, ["stream/abc_house.ytyp"]))
        self.assertEqual(stamp, {p: p.read_bytes() for p in self.house.rglob("*") if p.is_file()})

    def test_mistakes_are_named(self):
        for change, words in (({"do": "remove", "object": "prop_nothing"}, "no prop_nothing here"), ({"do": "move", "object": 0}, "nothing to change"),
                              ({"do": "remove", "object": 999}, "no object 999"), ({"do": "add", "model": "prop_bin_01a", "at": [50, 50, 0]}, "in no room"),
                              ({"do": "room", "room": "cellar", "blend": 1}, "no room"), ({"do": "add", "modl": "x"}, "unknown field"),
                              ({"do": "paint"}, "nothing known"), ({"do": "opening", "from": "hall", "to": "hall", "between": []}, "joins two rooms"),
                              ({"do": "remove", "object": "abc_house_lamp_0"}, "times abc_house_lamp_0")):
            with self.subTest(change):
                self.assertIn(words, self.edit(change, code=2)["error"])
        file = self.dir / "twice.json"
        file.write_text('{"changes": [{"do": "remove", "object": "prop_table_03"}]}', encoding="utf-8")
        self.assertIn("replace the files of the original", run("map", "edit", self.house, file, "--out", self.house, code=2)["error"])

    def test_a_plain_map_keeps_what_is_not_understood(self):
        grass = ('<instancedData><ImapLink/><PropInstanceList itemType="rage__fwPropInstanceListDef"/><GrassInstanceList itemType="rage__fwGrassInstanceListDef">'
                 '<Item><BatchAABB><min x="0" y="0" z="0" w="0"/><max x="1" y="1" z="1" w="0"/></BatchAABB><ScaleRange x="1" y="1" z="1"/>'
                 '<archetypeName>proc_grass_01</archetypeName><lodDist value="80"/><LodFadeStartDist value="10"/><LodInstFadeRange value="0.5"/>'
                 '<OrientToTerrain value="1"/><InstanceList><Item><Position>1 2 3</Position><NormalX value="1"/><NormalY value="2"/>'
                 '<Color>1 2 3</Color><Scale value="4"/><Ao value="5"/><Pad>0 0 0</Pad></Item></InstanceList></Item></GrassInstanceList></instancedData>')
        m = meta.new("CMapData", name="abc_yard", flags=2, contentFlags=1, instancedData=grass, streamingExtentsMin=(-500.0,) * 3,
                     streamingExtentsMax=(500.0,) * 3, entitiesExtentsMin=(-50.0,) * 3, entitiesExtentsMax=(50.0,) * 3,
                     entities=[meta.new("CEntityDef", archetypeName="prop_bench_01a", position=(1.0, 2.0, 3.0), lodDist=50.0)])
        (self.dir / "abc_yard.ymap.xml").write_text(meta.to_xml(m), encoding="utf-8")
        run("asset", "bin", self.dir / "abc_yard.ymap.xml", "--out", self.dir / "yard", code=0)
        file = self.dir / "yard.json"
        file.write_text('[{"do": "add", "model": "prop_bin_01a", "at": [100, 0, 5]}, {"do": "move", "object": 0, "by": [0, 0, 1]}]', encoding="utf-8")
        r = run("map", "edit", self.dir / "yard/abc_yard.ymap", file, "--out", self.dir / "yard2/abc_yard.ymap", code=0)
        self.assertEqual(r["files"], ["abc_yard.ymap"])
        y = meta.load(self.dir / "yard2/abc_yard.ymap")
        self.assertEqual(y["instancedData"], meta.OPAQUE, "the grass is still there")
        self.assertEqual([e["position"] for e in y["entities"]], [(1, 2, 4), (100, 0, 5)])
        self.assertEqual(y["streamingExtentsMin"], (-500, -500, -500), "a box never shrinks")
        self.assertGreater(y["entitiesExtentsMax"][0], 100)


@needs("rage", "blender")
class Reshape(Edit):
    """An annex: a wall is cut, a room added. The tests of Edit do not run again."""

    def test_an_annex(self):
        (self.dir / "annex.py").write_text(
            'cut([1.5, 4.8, 0], [2.6, 5.2, 2.2])\n'
            'look, solid = files["abc_house_living.ydr"], files["abc_house.ybn"]\n'
            'for lo, hi in ([1, 5, -0.1], [4, 8, 0]), ([0.9, 5.1, 0], [1, 8, 2.5]), ([4, 5.1, 0], [4.1, 8, 2.5]), ([0.9, 8, 0], [4.1, 8.1, 2.5]), ([0.9, 5, 2.5], [4.1, 8.1, 2.6]):\n'
            '    box(look, lo, hi)\n'
            '    box(solid, lo, hi, 0, room=4)\n', encoding="utf-8")
        stream = [self.house / "stream" / n for n in ("abc_house_living.ydr", "abc_house_ext.ydr", "abc_house.ybn")]
        r = run("asset", "script", *stream, "--run", self.dir / "annex.py", "--out", self.dir / "shape", code=0)
        self.assertEqual([len(x["triangles"]) for x in r["files"][:1]], [2], "before and after differ")
        self.assertFalse([x for x in r["files"] if "also_changed" in x], "materials, textures, lights and levels stay")
        whole = self.dir / "annexed"
        shutil.copytree(self.house, whole)
        for f in (self.dir / "shape").iterdir():
            shutil.copy(f, whole / "stream")
        file = self.dir / "annex.json"
        file.write_text(json.dumps([
            {"do": "fit", "model": "abc_house_living"}, {"do": "new_room", "name": "annex", "between": [[1, 5, 0], [4, 8, 2.5]]},
            {"do": "opening", "from": "living", "to": "annex", "between": [[1.5, 4.9, 0], [2.6, 5.1, 2.2]]},
            {"do": "add", "model": "prop_bin_01a", "room": "annex", "at": [3, 7]}]), encoding="utf-8")
        run("map", "edit", whole, file, "--out", whole, "--force", code=0)
        self.assertEqual(run("map", "check", whole, code=0)["findings"], [], "floor numbers, doorway and portal fit together")
        b = bounds.load(whole / "stream/abc_house.ybn")

        def solid(x, y, z) -> bool:
            """Is there a wall of the collision on the way along y at this place?"""
            for p in b["parts"]:
                for i, j, k, _ in p.triangles:
                    t = [p.vertices[n] for n in (i, j, k)]
                    n = geo.normal(t)
                    if abs(n[1]) > 0.9 * geo.length(n) > 0 and abs(t[0][1] - y) < 0.3:
                        d = (t[1][0] - t[0][0]) * (t[2][2] - t[0][2]) - (t[1][2] - t[0][2]) * (t[2][0] - t[0][0])
                        u = ((x - t[0][0]) * (t[2][2] - t[0][2]) - (z - t[0][2]) * (t[2][0] - t[0][0])) / d
                        v = ((t[1][0] - t[0][0]) * (z - t[0][2]) - (t[1][2] - t[0][2]) * (x - t[0][0])) / d
                        if u >= 0 and v >= 0 and u + v <= 1:
                            return True
            return False
        self.assertFalse(solid(2, 5, 1), "one walks through the opening")
        self.assertTrue(solid(3.3, 5, 1) and solid(2, 5, 2.5), "the wall beside and above it stands")

    def test_a_box_beside_a_solid_primitive_and_a_cut_that_removes_one(self):
        """`box` on a ybn of Bound Poly Box solids makes its own primitive instead of stretching one; `cut` removes a solid wholly inside."""
        script, prim = self.dir / "prime.py", self.dir / "prim"
        script.write_text('for o in meshes(files["abc_house.ybn"]):\n    mat = o.data.materials[0]\n    o.data.materials.clear()\n    o.data.materials.append(mat)\n'
                          '    o.sollum_type = "sollumz_bound_poly_box"\n', encoding="utf-8")
        prim_run = run("asset", "script", self.house / "stream/abc_house.ybn", "--run", script, "--out", prim, code=0)
        before = bounds.load(prim / "abc_house.ybn")
        self.assertTrue(before["parts"], "the house collision became solid primitives")
        before_polys = prim_run["files"][0]["polygons"]
        before_polys = before_polys[-1] if isinstance(before_polys, list) else before_polys
        script.write_text('box(files["abc_house.ybn"], [20, 20, 0], [21, 22, 1], 0)\n', encoding="utf-8")
        out = self.dir / "added"
        add_run = run("asset", "script", prim / "abc_house.ybn", "--run", script, "--out", out, code=0)
        self.assertEqual(add_run["files"][0]["polygons"], [before_polys, before_polys + 1], "a new primitive, not an expanded old one")
        # cut fully around the original shell only: every solid inside goes, the box at 20..21 stays
        lo, hi = [min(p.lo[k] for p in before["parts"]) - 1 for k in range(3)], [max(p.hi[k] for p in before["parts"]) + 1 for k in range(3)]
        script.write_text(f"cut({lo!r}, {hi!r})\n", encoding="utf-8")
        cut_out = self.dir / "cut_solids"
        r = run("asset", "script", out / "abc_house.ybn", "--run", script, "--out", cut_out, code=0)
        self.assertTrue(any("lay inside the opening and was removed" in s for s in r["script_said"]), r["script_said"])
        left = bounds.load(cut_out / "abc_house.ybn")
        self.assertEqual(len(left["parts"]), 1, [p.kind for p in left["parts"]])
        self.assertTrue(near(left["lo"], (20, 20, 0), 0.05) and near(left["hi"], (21, 22, 1), 0.05), (left["lo"], left["hi"]))

    def test_a_script_that_fails_says_where(self):
        (self.dir / "bad.py").write_text("cut([90, 90, 90], [91, 91, 91])\n", encoding="utf-8")
        r = run("asset", "script", self.house / "stream/abc_house.ybn", "--run", self.dir / "bad.py", "--out", self.dir / "none", code=2)
        self.assertIn("nothing lies inside the box", r["error"])
        self.assertFalse((self.dir / "none").exists())


for _name in [n for n in vars(Edit) if n.startswith("test_")]:
    setattr(Reshape, _name, None)

if __name__ == "__main__":
    unittest.main()

"""map: rotation, importers, placement maps, interiors, props, the rules (one trigger each), merging and the templates.

The interior and the prop are built once per class from their real commands and read back from the binary files.
"""
import copy
import json
import math
import random
import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

from support import ROOT, Temp, needs, run

from fivemforge import rage
from fivemforge.maps import bounds, check, geo, merge, meta, models, places, view
from fivemforge.maps.interior import parse
from fivemforge.maps.shell import Outside, Shell
from fivemforge.util import joaat

TEMPLATES = ROOT / "src/fivemforge/templates"
BENCH, BIN = "prop_bench_01a", "prop_bin_01a"
HOUSE = {
    "name": "abc_house", "at": [100.0, 200.0, 30.0], "heading": 90, "height": 2.8,
    "rooms": {
        "living": {"at": [0, 0], "size": [6, 5], "objects": [{"model": "prop_table_03", "at": [2, 2], "heading": 90}]},
        "hall": {"at": [6, 0], "size": [4, 7]},
        "attic": {"outline": [[0, 0], [10, 0], [10, 7], [6, 7], [6, 5], [0, 5]], "level": 1},
    },
    "openings": [
        {"type": "door", "from": "hall", "to": "outside", "side": "south", "at": 0.8, "locked": True},
        {"type": "arch", "from": "living", "to": "hall"},
        {"type": "window", "from": "living", "to": "outside", "side": "west"},
        {"type": "window", "from": "attic", "to": "outside", "side": "south", "count": 2},
    ],
    "stairs": [{"from": "hall", "to": "attic", "at": [9.2, 1.0], "direction": "north"}],
    "entity_sets": {"party": {"on": False, "objects": [{"model": "prop_xmas_tree_int", "at": [4, 3.5]}]}},
}


def near(a, b, by=1e-3) -> bool:
    return all(abs(x - y) <= by for x, y in zip(a, b))


class Rotation(unittest.TestCase):
    """r7 section 4: a ymap entity holds the inverse of its world rotation, an interior instance the rotation itself."""

    def test_stored_quaternions(self):
        quarter, h = geo.from_euler(0, 0, 90), math.sqrt(0.5)
        self.assertTrue(near(quarter, (0, 0, h, h)))
        self.assertTrue(near(geo.stored(quarter), (0, 0, -h, h)))
        self.assertTrue(near(geo.stored(quarter, mlo=True), (0, 0, h, h)))
        self.assertTrue(near(geo.rotate(quarter, (0, 1, 0)), (-1, 0, 0)), "heading 90 looks west")

    def test_degrees_survive(self):
        rnd = random.Random(1)
        for _ in range(500):
            e = (rnd.uniform(-89, 89), rnd.uniform(-179, 179), rnd.uniform(-179, 179))
            self.assertTrue(near(geo.to_euler(geo.world(geo.stored(geo.from_euler(*e)))), e, 1e-6), e)


class Import(Temp):
    MENYOO = """<?xml version="1.0"?><SpoonerPlacements><Placement><ModelHash>0x6ba514ac</ModelHash><Type>3</Type><Dynamic>false</Dynamic>
<FrozenPos>true</FrozenPos><HashName>prop_bench_01a</HashName>
<PositionRotation><X>1</X><Y>2</Y><Z>3</Z><Pitch>10</Pitch><Roll>20</Roll><Yaw>30</Yaw></PositionRotation>
<Attachment isAttached="false"/></Placement><Placement><ModelHash>0x1</ModelHash><Type>1</Type><PositionRotation/></Placement></SpoonerPlacements>"""
    EDITOR = """<Map><Objects><MapObject><Type>Prop</Type><Position><X>1</X><Y>2</Y><Z>3</Z></Position><Rotation><X>0</X><Y>0</Y><Z>90</Z></Rotation>
<Hash>1805980844</Hash><Dynamic>false</Dynamic><Quaternion><X>0</X><Y>0</Y><Z>0.7071</Z><W>0.7071</W></Quaternion></MapObject></Objects>
<RemoveFromWorld><MapObject><Hash>1805980844</Hash><Position><X>9</X><Y>8</Y><Z>7</Z></Position></MapObject></RemoveFromWorld></Map>"""
    FILES = {
        "menyoo.xml": (MENYOO, [(BENCH, (1, 2, 3), (10, 20, 30))]),
        "editor.xml": (EDITOR, [(BENCH, (1, 2, 3), (0, 0, 90))]),
        "old.ini": ("[1]\nx=1\ny=2\nz=3\nh=90\nModel=1805980844\nqx=0\nqy=0\nqz=0.7071\nqw=0.7071\nDynamic=0\n", [(BENCH, (1, 2, 3), (0, 0, 90))]),
        "config.lua": ("Config = {}\nConfig.Props = {\n {model = `prop_bench_01a`, coords = vector4(1.0, 2.0, 3.0, 90.0)},\n {prop = 'prop_bin_01a', "
                       "pos = vec3(4, 5, 6), rot = vec3(0, 0, 45.5)},\n"
                       " {hash = GetHashKey('prop_table_03'), coords = {x = 1, y = 2, z = 3, h = 10}}\n}\n",
                       [(BENCH, (1, 2, 3), (0, 0, 90)), (BIN, (4, 5, 6), (0, 0, 45.5)), ("prop_table_03", (1, 2, 3), (0, 0, 10))]),
        "list.json": ('{"props": [{"Model": "prop_bench_01a", "X": 1.5, "Y": 2, "Z": 3, "Heading": 90}]}', [(BENCH, (1.5, 2, 3), (0, 0, 90))]),
        "list.csv": ("model;x;y;z;heading\nprop_bin_01a;1;2;3;44\n", [(BIN, (1, 2, 3), (0, 0, 44))]),
        "coords.txt": ("vector4(100.5, -200.25, 30.0, 180.0)\n101, 102, 103\n",
                       [(BIN, (100.5, -200.25, 30), (0, 0, 180)), (BIN, (101, 102, 103), (0, 0, 0))]),
    }

    def rows(self, scene):
        return [(i.model, i.pos, geo.to_euler(i.rot)) for i in scene.items]

    def same(self, got, want):
        self.assertEqual([m for m, _, _ in got], [m for m, _, _ in want])
        for (_, p, r), (_, q, s) in zip(got, want):
            self.assertTrue(near(p, q) and near([(a - b + 180) % 360 for a, b in zip(r, s)], (180, 180, 180), 0.02), f"{p} {r}, expected {q} {s}")

    def test_every_format(self):
        for name, (text, want) in self.FILES.items():
            with self.subTest(name):
                self.same(self.rows(places.read(self.write(name, text), BIN)), want)
        self.assertEqual(sum(places.read(self.dir / "menyoo.xml").skipped.values()), 1, "the ped is counted, not lost in silence")
        self.assertEqual(places.read(self.dir / "editor.xml").removed[0]["pos"], (9.0, 8.0, 7.0))

    def test_every_export_reads_back(self):
        first = places.read(self.write("menyoo.xml", self.MENYOO))
        for ext in ("json", "lua", "csv", "xml"):
            with self.subTest(ext):
                r = run("map", "export", self.dir / "menyoo.xml", "--out", self.dir / f"out.{ext}", code=0)
                self.assertEqual(r["objects"], 1)
                self.same(self.rows(places.read(self.dir / f"out.{ext}")), self.rows(first))
        self.assertIn("--force", run("map", "export", self.dir / "menyoo.xml", "--out", self.dir / "out.lua", code=2)["fix"])


@needs("rage")
class Build(Temp):
    def build(self, spec, *more, code=0):
        return run("map", "build", self.write("map.json", json.dumps(spec)), "--out", self.dir / "abc_map", *more, code=code)

    def test_a_map_with_everything(self):
        r = self.build({
            "name": "abc_map",
            "objects": [{"model": BENCH, "at": [10, 20, 30], "heading": 90}, {"model": BIN, "at": [12, 20, 30], "rot": [10, 20, 30]}],
            "lights": [{"at": [10, 20, 33], "hours": [20, 6], "fixture": "bulb"}], "cars": [{"model": "speedo", "at": [15, 25, 30], "heading": 90}],
            "remove": [{"model": BIN, "at": [5, 5, 5], "radius": 0.5}]}, "--edition", "legacy")
        self.assertEqual((r["entities"], r["read_back"], r["removed"]["by_script"]), (3, "no findings", 1))
        m = meta.load(self.dir / "abc_map/stream/abc_map.ymap")
        bench = next(e for e in m["entities"] if meta.name_hash(e["archetypeName"]) == joaat(BENCH))
        self.assertTrue(near(bench["rotation"], (0, 0, -math.sqrt(0.5), math.sqrt(0.5))))
        self.assertEqual((m["flags"], m["contentFlags"] & 1, bench["lodLevel"], bench["parentIndex"]), (0, 1, "LODTYPES_DEPTH_ORPHANHD", -1))
        self.assertTrue(all(a < p < b for a, p, b in zip(m["entitiesExtentsMin"], bench["position"], m["entitiesExtentsMax"])))
        self.assertTrue(all(a < b for a, b in zip(m["streamingExtentsMin"], m["entitiesExtentsMin"])), "it loads before it is seen")
        car = m["carGenerators"][0]
        self.assertAlmostEqual(math.degrees(math.atan2(-car["orientX"], car["orientY"])) % 360, 90, places=2)
        self.assertEqual(run("check", self.dir / "abc_map", code=0)["findings"], [])
        text = (self.dir / "abc_map/fxmanifest.lua").read_text(encoding="utf-8")
        self.assertIn("this_is_a_map 'yes'", text)
        self.assertIn("'stream/abc_map.ytyp'", text)

    def test_building_again_changes_nothing_else(self):
        spec = {"name": "abc_map", "objects": [{"model": BENCH, "at": [10, 20, 30]}]}
        self.build(spec)
        before = {f: f.read_bytes() for f in (self.dir / "abc_map").rglob("*") if f.is_file()}
        (self.dir / "abc_map/own.lua").write_text("-- mine\n", encoding="utf-8")
        self.build(spec)
        self.assertEqual(before, {f: f.read_bytes() for f in before})
        self.assertTrue((self.dir / "abc_map/own.lua").is_file())

    def test_unknown_models_are_named(self):
        r = self.build({"name": "abc_map", "objects": [{"model": "prop_bensh_01a", "at": [10, 20, 30]}]}, code=None)
        self.assertIn(BENCH, json.dumps(r["unknown_models"]))

    def test_bad_specs_say_what_to_write(self):
        for spec, words in (
            ({"name": "abc_map"}, "place"),
            ({"name": "abc_map", "objects": [{"model": BENCH}]}, "[x, y, z]"),
            ({"name": "abc_map", "objects": [{"model": BENCH, "at": [1, 2, 99999]}]}, "metres"),
            ({"name": "abc_map", "object": []}, "objects"),
            ({"name": "abc_map", "lights": [{"at": [1, 2, 3], "hours": 5}]}, "[20, 6]"),
            ({"name": "abc_map", "import": ["nowhere.xml"]}, "path"),
        ):
            with self.subTest(spec):
                r = self.build(spec, code=2)
                self.assertIn(words, r["error"] + r["fix"])
        self.assertFalse((self.dir / "abc_map/stream").exists(), "nothing half finished stays")

    def test_files_of_others_stay(self):
        self.write("abc_map/stream/abc_map.ymap", "mine")
        self.assertIn("--force", self.build({"name": "abc_map", "objects": [{"model": BENCH, "at": [1, 2, 3]}]}, code=2)["fix"])
        self.assertEqual((self.dir / "abc_map/stream/abc_map.ymap").read_text(encoding="utf-8"), "mine")


def hit(origin, ray, tri):
    """(distance, front side) or None: Moeller and Trumbore, both sides."""
    a, b, c = tri
    e1, e2 = geo.sub(b, a), geo.sub(c, a)
    p = geo.cross(ray, e2)
    det = geo.dot(e1, p)
    if abs(det) < 1e-12:
        return None
    s = geo.scale(geo.sub(origin, a), 1 / det)
    u = geo.dot(s, p)
    q = geo.cross(s, e1)
    v = geo.dot(ray, q)
    t = geo.dot(e2, q)
    return (t, det > 0) if u >= -1e-7 and v >= -1e-7 and u + v <= 1 + 1e-7 and t > 1e-6 else None


def first(origin, ray, triangles):
    """The nearest surface; a rail is a sheet with two fronts, so of two at one distance the front counts."""
    return min((h for t in triangles if (h := hit(origin, ray, t))), key=lambda h: (round(h[0], 4), not h[1]), default=None)


def visual(mesh) -> list:
    return [[verts[i][0] for i in t] for verts, tris, _ in mesh.parts.values() for t in tris]


def solid(mesh: bounds.Mesh) -> list:
    return [[mesh.vertices[i] for i in t[:3]] for t in mesh.triangles]


class Geometry(unittest.TestCase):
    """Nobody can look or fall out of a room: every ray ends on the front of a surface or leaves through an opening."""

    @classmethod
    def setUpClass(cls):
        cls.plan = parse(copy.deepcopy(HOUSE), Path("."), "abc_house")
        cls.holes = [[c[0], c[i], c[i + 1]] for o in (*cls.plan.openings, *cls.plan.stairs) for c in [o.corners()] for i in (1, 2)]

    def rays(self, n, seed):
        rnd = random.Random(seed)
        for _ in range(n):
            yield geo.unit((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1)))

    def test_rooms_are_closed(self):
        for room in self.plan.rooms:
            part = Shell(room, self.plan).build()
            lo, _ = geo.bounds([(*p, z) for p in room.outline for z in (room.z, room.z + room.height)])
            eye = (lo[0] + 1.3, lo[1] + 1.1, room.z + 1.6)
            for name, triangles in (("model", visual(part.mesh)), ("collision", solid(part.hit))):
                with self.subTest(f"{room.name} {name}"):
                    for ray in self.rays(150, 7):
                        surface, hole = first(eye, ray, triangles), first(eye, ray, self.holes)
                        if hole and (not surface or hole[0] <= surface[0] + 0.25):
                            continue
                        self.assertIsNotNone(surface, f"nothing in direction {ray}")
                        self.assertTrue(surface[1], f"the back of a surface in direction {ray}")

    def test_the_outside_is_closed(self):
        triangles = visual(Outside(self.plan).build().mesh)
        rnd = random.Random(3)
        for i in range(120):
            turn = math.radians(3 * i)
            eye = (5 + 25 * math.cos(turn), 3 + 25 * math.sin(turn), rnd.uniform(1, 14))
            ray = geo.unit(geo.sub((rnd.uniform(0.5, 9.5), rnd.uniform(0.5, 4.5), rnd.uniform(0.5, 5.5)), eye))
            surface, hole = first(eye, ray, triangles), first(eye, ray, self.holes)
            if hole and (not surface or hole[0] <= surface[0] + 0.25):
                continue
            self.assertIsNotNone(surface)
            self.assertTrue(surface[1], f"the back of a wall from {eye}")

    def test_a_misspelled_timecycle_is_named(self):
        self.assertEqual(models.timecycle_notes(["int_extlight_small", "", "metro_tunnels"]), [])
        self.assertIn("int_extlight_small", models.timecycle_notes(["int_extligth_smal"])[0])

    def test_bad_specs_say_what_is_wrong(self):
        def broken(change):
            spec = copy.deepcopy(HOUSE)
            change(spec)
            with self.assertRaises(Exception) as e:
                parse(spec, Path("."), "abc_house")
            return f"{e.exception} {getattr(e.exception, 'fix', '')}"
        rooms, openings = "rooms", "openings"
        for change, words in (
            (lambda s: s.pop(rooms), "rooms"),
            (lambda s: s[rooms]["hall"].update(at=[5, 0]), "overlap"),
            (lambda s: s[openings][1].update(to="cellar"), "cellar"),
            (lambda s: s[openings][0].update(at=3.9), "wall"),
            (lambda s: s[openings][0].update(side="up"), "south"),
            (lambda s: s[openings].append({"type": "window", "from": "living", "to": "outside", "side": "west", "at": 2.6}), "overlap"),
            (lambda s: s[openings][0].update(type="gate"), "door"),
            (lambda s: s["materials"].update(wall="gold") if "materials" in s else s.update(materials={"wall": "gold"}), "gold"),
            (lambda s: s["rooms"]["hall"].update(wals={}), "walls"),
            (lambda s: s["stairs"][0].update(direction="west"), "stairs"),
        ):
            with self.subTest(words):
                self.assertIn(words, broken(change))


@needs("rage")
class Interior(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp(prefix="forge-test-"))
        cls.addClassCleanup(shutil.rmtree, cls.dir, ignore_errors=True)
        (cls.dir / "house.json").write_text(json.dumps(HOUSE), encoding="utf-8")
        cls.out = cls.dir / "abc_house"
        cls.result = run("map", "mlo", cls.dir / "house.json", "--out", cls.out, code=0)
        cls.files = check.load(check.files(cls.out), cls.out)
        cls.types = cls.files.types["abc_house"][1]
        cls.mlo = next(a for a in cls.types["archetypes"] if a["_type"] == "CMloArchetypeDef")
        cls.ymap = cls.files.maps["abc_house_milo_"][1]

    def test_a_rebuild_removes_old_room_meshes_even_without_the_record(self):
        out, spec = self.dir / "rebuilt", self.dir / "rebuilt.json"
        two = copy.deepcopy(HOUSE)
        two["name"] = "abc_rebuilt"
        spec.write_text(json.dumps(two), encoding="utf-8")
        run("map", "mlo", spec, "--out", out, code=0)
        self.assertTrue((out / "stream/abc_rebuilt_living.ydr").is_file())
        (out / ".mapbuild.json").unlink()
        (out / "stream/someone_else.ydr").write_bytes(b"not ours")
        one = copy.deepcopy(two)
        one["rooms"] = {"hall": {"at": [0, 0], "size": [4, 7]}}
        one["openings"] = [{"type": "door", "from": "hall", "to": "outside", "side": "south", "at": 0.8}]
        del one["stairs"], one["entity_sets"]
        spec.write_text(json.dumps(one), encoding="utf-8")
        run("map", "mlo", spec, "--out", out, "--force", code=0)
        self.assertFalse((out / "stream/abc_rebuilt_living.ydr").exists())
        self.assertFalse((out / "stream/abc_rebuilt_attic.ydr").exists())
        self.assertTrue((out / "stream/abc_rebuilt_hall.ydr").is_file())
        self.assertTrue((out / "stream/someone_else.ydr").is_file(), "another name is not the build's")

    def test_it_reads_back_clean(self):
        self.assertEqual(self.result["read_back"], "no findings")
        self.assertEqual(self.result["not_tested"], "loading in the game")
        self.assertNotIn("unknown_models", self.result)
        self.assertEqual(run("map", "check", self.out, code=0)["findings"], [])
        self.assertEqual(run("check", self.out, code=0)["findings"], [])

    def test_portals_look_from_room_to_room(self):
        boxes = [(r["bbMin"], r["bbMax"]) for r in self.mlo["rooms"]]

        def where(p):
            return next((i for i, (lo, hi) in enumerate(boxes) if i and all(a - 0.01 <= c <= b + 0.01 for a, c, b in zip(lo, p, hi))), 0)
        self.assertEqual(len(self.mlo["portals"]), 6)
        for p in self.mlo["portals"]:
            c = [q[:3] for q in p["corners"]]
            n, mid = geo.unit(geo.normal(c[:3])), geo.scale(geo.add(geo.add(c[0], c[1]), geo.add(c[2], c[3])), 0.25)
            self.assertEqual((where(geo.sub(mid, geo.scale(n, 0.6))), where(geo.add(mid, geo.scale(n, 0.6)))), (p["roomFrom"], p["roomTo"]))

    def test_floors_carry_the_number_of_their_room(self):
        _, b = self.files.bounds["abc_house"]
        self.assertEqual({s.room for p in b["parts"] for s in p.surfaces}, {1, 2, 3})
        self.assertTrue(all(p.flags[0] and p.flags[1] for p in b["parts"]))

    def test_the_instance(self):
        e = self.ymap["entities"][0]
        self.assertEqual((e["_type"], self.ymap["contentFlags"], self.ymap["flags"]), ("CMloInstanceDef", 73, 0))
        self.assertTrue(near(e["position"], (100, 200, 30)) and near(e["rotation"], (0, 0, math.sqrt(0.5), math.sqrt(0.5))))
        self.assertEqual((e["numExitPortals"], len(e["defaultEntitySets"])), (4, 0))
        self.assertEqual(self.mlo["entitySets"][0]["name"], "party")

    def test_the_door_is_a_door_and_hangs_on_its_portal(self):
        door = next(a for a in self.types["archetypes"] if a["name"] == "abc_house_door")
        self.assertEqual((door["specialAttribute"], door["flags"] & (1 << 26 | 1 << 17)), (7, 1 << 26 | 1 << 17))
        i = next(i for i, e in enumerate(self.mlo["entities"]) if e["archetypeName"] == "abc_house_door")
        self.assertTrue(any(i in p["attachedObjects"] for p in self.mlo["portals"]))
        self.assertFalse(any(i in r["attachedObjects"] for r in self.mlo["rooms"]))
        self.assertFalse(self.mlo["entities"][i]["flags"] & 32, "a static door does not move")
        # plan (6.8, 0) turned by 90 degrees lies at x 100, y 206.8; the hinge is half a door beside it
        at = self.result["doors"][0]["coords"][0]
        self.assertTrue(abs(at[0] - 100) < 0.02 and 0.3 < abs(at[1] - 206.8) < 0.6, at)

    def test_a_hole_in_the_floor_is_found(self):
        """The builder's floors meet in every doorway and carry the number of their room; a file of somebody else may not."""
        whole = bounds.load(self.out / "stream/abc_house.ybn")
        self.assertEqual(check.floors(self.mlo, whole, "x.ybn"), [])

        def without(leave_out):
            parts = []
            for p in whole["parts"]:
                p = copy.copy(p)
                p.triangles = [t for t in p.triangles if not leave_out([p.vertices[i] for i in t[:3]], p.surfaces[t[3]].room)]
                parts.append(p)
            return check.floors(self.mlo, {**whole, "parts": parts}, "x.ybn")
        self.assertIn("no floor carries the number of abc_house_hall", without(lambda corners, room: room == 2)[0].message)

        arch = next(p for p in self.mlo["portals"] if (p["roomFrom"], p["roomTo"]) == (1, 2))
        x, y = (sum(c[k] for c in arch["corners"]) / 4 for k in (0, 1))
        n = geo.unit(geo.normal([c[:3] for c in arch["corners"][:3]]))

        def plate(at, room):
            cx, cy = x + n[0] * at, y + n[1] * at
            mesh = bounds.Mesh()
            mesh.polygon([(cx - .2, cy - .2, 0), (cx + .2, cy - .2, 0), (cx + .2, cy + .2, 0), (cx - .2, cy + .2, 0)],
                         bounds.Surface(room=room))
            return bounds.Part("GeometryBVH", (0, 0, 0), (1, 1, 1), vertices=mesh.vertices, triangles=mesh.triangles, surfaces=mesh.surfaces)
        only_arch = {**self.mlo, "portals": [arch]}
        rows = check.floors(only_arch, {"parts": [plate(-0.6, 1), plate(0.6, 2), plate(9, 3)]}, "x.ybn")
        self.assertEqual([(f.rule, "hole in the doorway" in f.message) for f in rows], [("MLO-FLOOR", True)])
        self.assertEqual(check.floors(only_arch, {"parts": [plate(-0.6, 1), plate(9, 2), plate(9, 3)]}, "x.ybn"), [],
                         "a ledge: interiors of the game have those")

    def test_info_and_plan(self):
        r = run("map", "info", self.out, "--picture", self.dir / "plan.png", code=0)
        self.assertLess(len(json.dumps(r)), 8000)
        text = json.dumps(r)
        for word in ("living", "hall", "attic", "party"):
            self.assertIn(word, text)
        data = (self.dir / "plan.png").read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        wide, high = struct.unpack(">II", data[16:24])
        self.assertTrue(400 < wide < 4000 and 300 < high < 4000)
        raw, at = b"", 8
        while at < len(data):
            n, kind = struct.unpack(">I4s", data[at:at + 8])
            raw, at = raw + data[at + 8:at + 8 + n] * (kind == b"IDAT"), at + 12 + n
        self.assertGreater(len(set(zlib.decompress(raw))), 20, "something is drawn")

    def test_the_outer_shell_can_be_exported(self):
        run("map", "export", self.out, "--out", self.dir / "shell.csv", code=0)
        self.assertEqual((self.dir / "shell.csv").read_text(encoding="utf-8").splitlines()[1], "abc_house_ext,100,200,30,0,0,90")

    def test_damaged_files_are_reported(self):
        """Bytes turned over in the packed file never end in a crash of the reader."""
        rnd, box = random.Random(5), self.dir / "damaged"
        box.mkdir()
        for name in ("abc_house.ytyp", "abc_house_milo_.ymap", "abc_house.ybn"):
            data = (self.out / "stream" / name).read_bytes()
            raw = zlib.decompressobj(-15).decompress(data[16:])
            for n in range(40):
                bad = bytearray(raw)
                for _ in range(3):
                    bad[rnd.randrange(min(len(bad), 4000) if n % 2 else len(bad))] = rnd.randrange(256)
                pack = zlib.compressobj(1, zlib.DEFLATED, -15)
                whole = data[:16] + pack.compress(bytes(bad)) + pack.flush()
                (box / name).write_bytes(whole if n % 8 else whole[:rnd.randrange(len(whole))])
                check.check(check.load(check.sort([box / name]), box))

    # -- the rules: each one is quiet above and speaks here

    def found(self, rule, change, what="mlo"):
        """Findings after `change` was made to a copy of the interior, its ymap or its set of files."""
        files = copy.copy(self.files)
        types, ymap = copy.deepcopy(self.types), copy.deepcopy(self.ymap)
        mlo = next(a for a in types["archetypes"] if a["_type"] == "CMloArchetypeDef")
        files.types, files.maps, files.bounds = {"abc_house": (self.files.types["abc_house"][0],
                                                               types)}, {"abc_house_milo_": (self.files.maps["abc_house_milo_"][0],
                                                                                             ymap)}, dict(self.files.bounds)
        change({"mlo": mlo, "ymap": ymap, "types": types, "files": files}[what])
        got = {f.rule for f in [*check.check(files), *check.missing_models(files, set())]}
        self.assertIn(rule, got)
        return got

    def test_interior_rules(self):
        def portal(**values):
            return lambda m: m["portals"][1].update(values)
        corners = self.mlo["portals"][1]["corners"]
        for rule, change in {
            "MLO-LIMBO": lambda m: m["rooms"][0].update(name="cellar"),
            "MLO-ROOM": lambda m: m["rooms"][1]["attachedObjects"].pop(),
            "MLO-INDEX": lambda m: m["rooms"][1]["attachedObjects"].append(999),
            "MLO-PORTALCOUNT": lambda m: m["rooms"][1].update(portalCount=9),
            "MLO-SET": lambda m: m["entitySets"][0]["locations"].append(1),
            "MLO-UNREACHED": lambda m: m.update(portals=[p for p in m["portals"] if 3 not in (p["roomFrom"], p["roomTo"])]),
            "MLO-BUDGET": lambda m: m["entities"].extend({**m["entities"][0], "archetypeName": f"abc_{i}"} for i in range(400)),
            "MAP-MODEL": lambda m: m["entities"][0].update(archetypeName="abc_nothing"),
            "MAP-ROTATION": lambda m: m["entities"][0].update(rotation=(0, 0, 0, 0)),
            "MAP-DOUBLE": lambda m: m["entities"].append(dict(m["entities"][0])),
        }.items():
            with self.subTest(rule):
                self.found(rule, change)
        for name, change in {"reversed": portal(corners=corners[::-1]), "three corners": portal(corners=corners[:3]),
                             "from limbo": portal(roomFrom=0, roomTo=1),
                             "crossed": portal(corners=[corners[0], corners[2], corners[1], corners[3]]), "no area": portal(corners=[corners[0]] * 4),
                             "bent": portal(corners=[*corners[:3], tuple(c + 2 for c in corners[3])])}.items():
            with self.subTest(name):
                self.found("MLO-PORTAL", change)

    def test_a_room_that_lists_an_entity_twice_is_one_room(self):
        def change(m):
            m["portals"][0]["corners"] = [m["portals"][0]["corners"][0]] * 4
            m["rooms"][1]["attachedObjects"].append(m["rooms"][1]["attachedObjects"][0])
        self.assertNotIn("MLO-ROOM", self.found("MLO-PORTAL", change))

    def test_map_rules(self):
        def entity(**values):
            return lambda m: m["entities"][0].update(values)
        for rule, change in {
            "YMAP-NAME": lambda m: m.update(name="other"),
            "MAP-EXTENTS": lambda m: m.update(streamingExtentsMax=(0.0, 0.0, 0.0), streamingExtentsMin=(-1.0, -1.0, -1.0)),
            "MAP-HIERARCHY": entity(parentIndex=40),
            "MAP-ORPHAN": entity(lodLevel="LODTYPES_DEPTH_HD"),
            "MAP-CONTENT": lambda m: m.update(contentFlags=0),
            "MLO-INSTANCE": lambda m: m.update(contentFlags=65),
            "MLO-EXITS": entity(numExitPortals=0),
        }.items():
            with self.subTest(rule):
                self.found(rule, change, "ymap")
        self.found("MAP-NAME", lambda m: m.update(name="other"), "types")
        got = self.found(
            "YTYP-NAME", lambda m: m.update(name="other", archetypes=[a for a in m["archetypes"] if a["_type"] != "CMloArchetypeDef"]), "types"
        )
        self.assertNotIn("MAP-NAME", got, "props with two names are a note, an interior with two names is an error")
        self.found("MLO-INSTANCE", lambda m: m["entities"].append({**m["entities"][0], "position": (0.0, 0.0, 0.0)}), "ymap")

    def test_collision_rules(self):
        self.found("MLO-COLLISION", lambda f: f.bounds.clear(), "files")
        _, b = self.files.bounds["abc_house"]
        part = b["parts"][0]

        def rules(**more):
            return {f.rule for f in check.collision({"parts": [part], "problems": [], **more}, "x.ybn", 4, "abc")}
        self.assertEqual(rules(), set())
        self.assertEqual(rules(problems=["the root is a GeometryBVH"]), {"COL-ROOT"})
        self.assertEqual({f.rule for f in check.collision(b, "x.ybn", 2, "abc")}, {"MLO-COLLISION"}, "a room number that does not exist")
        quiet, large = copy.copy(part), copy.copy(part)
        quiet.flags, large.points = (0, 0), 30000
        self.assertEqual(rules(parts=[quiet]), {"COL-FLAGS"})
        self.assertEqual(rules(parts=[large]), {"COL-SIZE"})

    def test_manifest_rules(self):
        def rules(says_map=True, asked=("stream/abc_house.ytyp",), proxies=False, files=self.files):
            return [f.rule for f in check.manifest(files, says_map, list(asked), proxies)]
        self.assertEqual(rules(), [])
        self.assertEqual(rules(asked=["stream/*.ytyp"]), [])
        self.assertEqual(rules(says_map=False), ["MAP-MANIFEST"])
        self.assertEqual(rules(proxies=True), ["MAP-PROXY"])
        self.assertEqual(rules(asked=()), [], "_manifest.ymf names it, that is enough")
        bare = copy.copy(self.files)
        bare.manifests = []
        self.assertEqual(rules(asked=(), files=bare), ["MAP-MANIFEST"])
        old = copy.copy(self.files)
        old.maps = {"vb_38": self.files.maps["abc_house_milo_"]}
        self.assertEqual(rules(files=old), ["MAP-TWIN"])
        self.assertEqual([f.rule for f in check.enhanced(self.files)], ["MLO-ENHANCED"])

    def test_every_rule_has_a_trigger(self):
        text = "".join(f.read_text(encoding="utf-8") for f in Path(__file__).parent.glob("test_map*.py"))
        self.assertEqual([r for r in check.RULES if f'"{r}"' not in text], [])


@needs("rage")
class Cellar(Temp):
    """An interior below ground on two levels: heights, the way in, things in the wrong place."""
    SPEC = {
        "name": "abc_cellar", "at": [100.0, 200.0, -30.0], "height": 3, "outside": False, "entrance": [90.0, 200.0, 30.0, 180], "inside": [1, 1],
        "rooms": {
            "bar": {"at": [0, 0], "size": [6, 5]},
            "landing": {"at": [6, 0], "size": [4, 5], "level": 1, "lights": [{"at": [8, 2, 2.5], "fixture": "bulb"}],
                        "objects": [{"model": "prop_table_03", "at": [7, 3, 0.5]},
                                    {"model": "v_ilev_ph_gendoor004", "at": [7, 1], "static": True}, {"model": "v_ilev_ph_gendoor004", "at": [8, 1]}]},
        },
    }

    def build(self, **more):
        spec = {**copy.deepcopy(self.SPEC), **more}
        (self.dir / "cellar.json").write_text(json.dumps(spec), encoding="utf-8")
        out = self.dir / "abc_cellar"
        return run("map", "mlo", self.dir / "cellar.json", "--out", out, code=0), out

    def test_heights_count_from_the_floor_of_the_room(self):
        r, out = self.build()
        mlo = next(a for a in meta.load(out / "stream/abc_cellar.ytyp")["archetypes"] if a["_type"] == "CMloArchetypeDef")
        known = {meta.name_hash(n): n for n in ("prop_table_03", "v_ilev_ph_gendoor004", "abc_cellar_lamp_0", "abc_cellar_lamp_1")}
        rows = [(known.get(meta.name_hash(e["archetypeName"])), e) for e in mlo["entities"]]
        table = next(e for n, e in rows if n == "prop_table_03")
        self.assertAlmostEqual(table["position"][2], 3.3 + 0.5, places=3)
        lamp = next(e for n, e in rows if n and "lamp" in n and abs(e["position"][0] - 8) < 0.01)
        self.assertAlmostEqual(lamp["position"][2], 3.3 + 2.5, places=3)
        self.assertEqual([bool(e["flags"] & 32) for n, e in rows if n == "v_ilev_ph_gendoor004"], [True, False], "static holds a door leaf still")
        self.assertFalse([n for n in r.get("notes", []) if " m " in n], r.get("notes"))

    def test_what_stands_outside_its_room_is_named(self):
        r, _ = self.build(rooms={"bar": {"at": [0, 0], "size": [6, 5], "lights": [{"at": [2, 2, -3]}], "objects": [
            {"model": "prop_table_03", "at": [2, 2, -2.5]}, {"model": "prop_table_03", "at": [13, 2]}, {"model": "prop_table_03", "at": [0.4, 2]}]}},
            entity_sets={"high": {"objects": [{"model": "prop_table_03", "room": "bar", "at": [2, 2, 6]}]}})
        text = "\n".join(r["notes"])
        for words in ("lights: the light at [2.0, 2.0, -3", "objects[0] prop_table_03 is", "below the floor of bar", "objects[1] prop_table_03 is",
                      "beside the walls of bar", "above the ceiling of bar"):
            self.assertIn(words, text)
        self.assertNotIn("objects[2]", text)

    @needs("sim")
    def test_the_way_in(self):
        """Without a doorway to the street the scripts take players in and out, and the tests of the template follow the interior."""
        path = self.dir / "abc_cellar"
        run("new", "mlo", "abc_cellar", "--in", self.dir, code=0)
        r, _ = self.build()
        self.assertFalse([n for n in r.get("notes", []) if "no way in" in n])
        lua = (path / "shared/interior.lua").read_text(encoding="utf-8")
        self.assertIn("entrance = vec4(90.000, 200.000, 31.000, 180.0)", lua)
        self.assertIn("coords = vec3(101.000, 201.000, -29.000)", lua)
        self.assertEqual(run("check", path, code=0)["findings"], [])
        self.assertGreaterEqual(run("test", path, code=0)["passed"], 5)
        self.assertTrue([n for n in self.build(entrance=None)[0]["notes"] if "no way in" in n])

    @needs("blender")
    def test_pictures_of_every_room_and_storey(self):
        """Props of the game come out of the installed one. Without it they are boxes, and the answer names them."""
        _, out = self.build()
        prop = run("map", "prop", glb(self.dir / "table.glb"), "--name", "prop_table_03", "--out", self.dir / "abc_table", code=0)
        self.assertEqual(prop["read_back"], "no findings")
        with mock.patch.object(view, "from_game", lambda names: ({}, [])):
            r = view.render(out, self.dir / "a")
        self.assertEqual([p["view"] for p in r["pictures"]], ["abc_cellar_bar", "abc_cellar_landing", "level_0", "level_1"])
        self.assertEqual(r["drawn_as_boxes"], ["prop_table_03", "v_ilev_ph_gendoor004"])
        with mock.patch.object(view, "from_game", lambda names: ({"prop_table_03": self.dir / "abc_table/stream/prop_table_03.ydr"}, [])):
            r = view.render(out, self.dir / "b", room="bar")
        self.assertEqual([p["view"] for p in r["pictures"]], [f"abc_cellar_bar{n}" for n in ("", "_90", "_180", "_270")])
        self.assertEqual(r["drawn_as_boxes"], ["v_ilev_ph_gendoor004"])

    @needs("blender")
    def test_encrypted_models_stand_as_what_is_open_of_them(self):
        """Escrow leaves the ytyp and the collision open: furniture becomes its box, walls come from the collision, far objects stay out."""
        _, out = self.build()
        for f in out.rglob("*.ydr"):
            f.write_bytes(b"FXAP" + f.read_bytes()[4:])
        ymap = next(out.rglob("*.ymap"))
        m = meta.load(ymap)
        m["entities"].append(meta.new("CEntityDef", archetypeName="prop_table_03", guid=9, position=(900.0, 200.0, 30.0),
                                      rotation=(0.0, 0.0, 0.0, 1.0), lodDist=50.0))
        (self.dir / "m.ymap.xml").write_text(meta.to_xml(m), encoding="utf-8")
        rage.to_bin(self.dir / "m.ymap.xml", ymap)
        with mock.patch.object(view, "from_game", lambda names: ({}, [])):
            r = view.render(out, self.dir / "locked")
        self.assertEqual([p["view"] for p in r["pictures"]][:4], ["abc_cellar_bar", "abc_cellar_landing", "level_0", "level_1"])
        self.assertIn("collision", r["encrypted"]["walls"])
        self.assertIn("1 objects more than 60 m", r["left_out"])
        self.assertNotIn("no_standing_room", r)

    def test_a_small_encrypted_model_is_a_box_and_a_lone_one_an_error(self):
        _, out = self.build()
        found = check.files(out)
        kinds = [{"_type": "CBaseArchetypeDef", "name": n, "bbMin": (0, 0, 0), "bbMax": (s, s, 1)} for n, s in (("abc_desk", 2), ("abc_hall", 30))]
        with mock.patch.object(meta, "load", lambda *a: {"archetypes": kinds}):
            boxes, walls = view.stand_ins(found, dict.fromkeys(("abc_desk", "abc_hall")), [])
        self.assertEqual((boxes, walls), ({"abc_desk": [[0, 0, 0], [2, 2, 1]]}, ["abc_hall"]))
        (self.dir / "lone").mkdir()
        (self.dir / "lone/abc_x.ydr").write_bytes(b"FXAP" + bytes(200))
        self.assertIn("encrypted", run("map", "view", self.dir / "lone", "--out", self.dir / "x", code=2)["error"])

    def test_names_and_places_that_are_wrong(self):
        for more, words in (({"rooms": {"b": {"at": [0, 0], "size": [4, 4]}}}, "the name of a room"), ({"entrance": [1, 2, 3]}, "entrance"),
                            ({"inside": [50, 50]}, "in no room")):
            with self.subTest(words):
                (self.dir / "bad.json").write_text(json.dumps({**self.SPEC, **more}), encoding="utf-8")
                self.assertIn(words, run("map", "mlo", self.dir / "bad.json", "--out", self.dir / "bad", code=2)["error"])


class Files(Temp):
    """Broken and foreign files."""

    def test_unreadable_files(self):
        for name, content in {"a.ymap": b"RSC7 broken", "b.ytyp": b"", "c.ybn": b"nothing", "d.ymap": b"<CMapTypes/>"}.items():
            (self.dir / name).write_bytes(content)
        r = run("map", "check", self.dir, code=1)
        self.assertEqual([f["rule"] for f in r["findings"]], ["MAP-READ"] * 4)
        self.assertTrue(run("map", "info", self.dir, code=2)["fix"])

    def test_unknown_xml_field_and_size(self):
        text = meta.to_xml(meta.new("CMapData", name="abc_x")).replace("<flags ", "<flagz ")
        self.write("abc_x.ymap.xml", text)
        self.assertIn("MAP-FIELD", {f["rule"] for f in run("map", "check", self.dir / "abc_x.ymap.xml", code=1)["findings"]})
        with (self.dir / "big.ydr").open("wb") as f:
            f.truncate(17 << 20)
        self.assertEqual([f.rule for f in check.sizes(check.files(self.dir), self.dir)], ["MAP-SIZE"])

    def test_wrong_calls_are_answered(self):
        self.write("empty/readme.txt", "x")
        self.write("spec.json", "{ not json")
        self.write("rooms.json", '{"rooms": {}, "at": [1, 2, 3]}')
        self.assertIn("map mlo", run("map", "build", self.dir / "rooms.json", "--out", self.dir / "x", code=2)["next"])
        for argv in (["map"], ["map", "build"], ["map", "mlo", "nowhere.json", "--out", "x"], ["map", "build", self.dir / "spec.json"],
                     ["map", "build", self.dir / "spec.json", "--out", self.dir / "x"],
                     ["map", "mlo", self.dir / "spec.json", "--out", self.dir / "x"],
                     ["map", "prop", self.dir / "spec.json", "--out", self.dir / "x"], ["map", "check", self.dir / "empty"],
                     ["map", "info", self.dir / "nowhere"], ["map", "info", self.dir, "--picture", self.dir / "x.jpg"],
                     ["map", "view", self.dir / "empty", "--out", self.dir / "x"], ["map", "merge"],
                     ["map", "merge", self.dir / "empty"],
                     ["map", "export", self.dir / "empty", "--out", self.dir / "x.lua"],
                     ["map", "export", self.dir / "spec.json", "--out", self.dir / "x.abc"], ["map", "fly", "x"]):
            with self.subTest(argv):
                r = run(*argv, code=2)
                self.assertTrue(r["error"] and r["fix"])


class Merge(Temp):
    def ymap(self, rows, **values):
        """[(model, guid, x)] as a CMapData."""
        entities = [meta.new("CEntityDef", archetypeName=m, guid=g, position=(float(x), 0.0, 30.0), rotation=(0.0, 0.0, 0.0, 1.0), lodDist=50.0,
                             parentIndex=-1,
                             lodLevel="LODTYPES_DEPTH_ORPHANHD") for m, g, x in rows]
        return meta.new("CMapData", name="vb_01", contentFlags=1, entities=entities, streamingExtentsMin=(-99.0,) * 3,
                        streamingExtentsMax=(99.0,) * 3,
                        entitiesExtentsMin=(-50.0,) * 3, entitiesExtentsMax=(50.0,) * 3, **values)

    GAME = [(BENCH, 1, 0), (BIN, 2, 5), (BENCH, 3, 10), (BIN, 4, 15)]

    def test_both_edits_survive(self):
        a = self.ymap([(BENCH, 1, 0), (BENCH, 3, 11), (BIN, 4, 15), ("abc_new", 9, 20)])   # removed 2, moved 3, added 9
        b = self.ymap([(BIN, 2, 5), (BENCH, 3, 10), (BIN, 4, 15), ("xyz_new", 9, 30)])     # removed 1, added 9
        out, report = merge.merge(self.ymap(self.GAME), {"a": a, "b": b})
        self.assertEqual([(e["archetypeName"], e["position"][0]) for e in out["entities"]],
                         [(BENCH, 11), (BIN, 15), ("abc_new", 20), ("xyz_new", 30)])
        self.assertEqual(report["edits"], {"a": {"removed": 1, "moved": 1, "added": 1}, "b": {"removed": 1, "moved": 0, "added": 1}})
        self.assertNotIn("clashes", report)

    def test_a_clash_is_reported(self):
        a, b = self.ymap([(BENCH, 1, 1), *self.GAME[1:]]), self.ymap([(BENCH, 1, 2), *self.GAME[1:]])
        out, report = merge.merge(self.ymap(self.GAME), {"a": a, "b": b})
        self.assertEqual(out["entities"][0]["position"][0], 1)
        self.assertIn("a wins", report["clashes"][0])

    def test_a_parent_map_keeps_its_order(self):
        out, _ = merge.merge(self.ymap(self.GAME, flags=2), {"a": self.ymap(self.GAME[1:], flags=2)})
        self.assertEqual(len(out["entities"]), 4)
        self.assertEqual(out["entities"][0]["position"][2], merge.HIDDEN)

    def test_children_follow_their_parent(self):
        game = self.ymap(self.GAME)
        game["entities"][3]["parentIndex"], game["entities"][2]["numChildren"] = 2, 1
        gone = copy.deepcopy(game)
        merge.drop(gone, {0})
        self.assertEqual(gone["entities"][2]["parentIndex"], 1)

    @needs("rage")
    def test_the_command(self):
        for who, rows in {"game": self.GAME, "one": self.GAME[1:], "two": self.GAME[:3]}.items():
            self.write(f"{who}/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nthis_is_a_map 'yes'\n")
            self.write(f"{who}/stream/vb_01.ymap.xml", meta.to_xml(self.ymap(rows)))
        shutil.move(self.dir / "game", self.dir / "original")
        rows = run("map", "merge", self.dir / "one", self.dir / "two", code=1)["conflicts"]
        self.assertEqual(len(rows), 1)
        self.assertIn("vb_01.ymap", rows[0]["what"])
        files = [self.dir / w / "stream/vb_01.ymap.xml" for w in ("one", "two", "original")]
        r = run("map", "merge", files[0], files[1], "--vanilla", files[2], "--out", self.dir / "abc_merged", code=0)
        self.assertEqual(r["entities"], 2)
        self.assertEqual([round(e["position"][0]) for e in meta.load(self.dir / "abc_merged/stream/vb_01.ymap")["entities"]], [5, 10])


def glb(path: Path):
    """A crate of 1 x 1 x 1 m with a nose at +Z, the front of a glTF file, and one red material."""
    def box(lo, hi):
        c = [[(lo, hi)[i >> a & 1][a] for a in range(3)] for i in range(8)]
        faces = ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5))
        return [c[f[i]] for f in faces for i in (0, 1, 2, 0, 2, 3)]
    points = box((-0.5, 0, -0.5), (0.5, 1, 0.5)) + box((-0.1, 0.4, 0.5), (0.1, 0.6, 0.9))
    data = b"".join(struct.pack("<3f", *p) for p in points)
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}], "buffers": [{"byteLength": len(data)}],
           "bufferViews": [{"buffer": 0, "byteLength": len(data)}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(points), "type": "VEC3", "min": [-0.5, 0, -0.5],
                          "max": [0.5, 1, 0.9]}],
           "materials": [{"pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.05, 0.05, 1], "metallicFactor": 0}}]}
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(data)) + struct.pack("<I4s", len(text),
                                                                                                b"JSON") + text + struct.pack("<I4s", len(data),
                                                                                                                              b"BIN\0") + data)
    return path


def picture(width: int, height: int, pixel) -> bytes:
    raw = b"".join(b"\0" + b"".join(bytes(pixel(x, y)) for x in range(width)) for y in range(height))

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(
        b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def signs(path: Path, materials: list, images: list):
    """One upright 2 x 1 m panel per material, side by side, with the whole picture on it."""
    data, views, accessors, primitives = b"", [], [], []

    def add(blob, **more):
        nonlocal data
        views.append({"buffer": 0, "byteOffset": len(data), "byteLength": len(blob)})
        data += blob + b"\0" * (-len(blob) % 4)
        if more:
            accessors.append({"bufferView": len(views) - 1, "componentType": 5126, **more})
            return len(accessors) - 1
        return len(views) - 1
    for n in range(len(materials)):
        x, corners = n * 3.0, ((0, 0), (1, 0), (1, 1), (0, 0), (1, 1), (0, 1))
        pos = add(b"".join(struct.pack("<3f", x + 2 * u, v, 0) for u, v in corners), count=6, type="VEC3", min=[x, 0, 0], max=[x + 2, 1, 0])
        uv = add(b"".join(struct.pack("<2f", u, 1 - v) for u, v in corners), count=6, type="VEC2")
        primitives.append({"attributes": {"POSITION": pos, "TEXCOORD_0": uv}, "material": n})
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}], "meshes": [{"primitives": primitives}],
           "materials": materials, "textures": [{"source": n} for n in range(len(images))],
           "images": [{"bufferView": add(i), "mimeType": "image/png", "name": f"p{n}"} for n, i in enumerate(images)],
           "bufferViews": views, "accessors": accessors, "buffers": [{"byteLength": len(data)}]}
    text = json.dumps(doc).encode()
    text += b" " * (-len(text) % 4)
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(text) + len(data)) + struct.pack("<I4s", len(text), b"JSON") + text
                     + struct.pack("<I4s", len(data), b"BIN\0") + data)
    return path


@needs("rage", "blender")
class Prop(Temp):
    def test_neon_letters_shine(self):
        """Thin bright lines on a dark sign: four samples per triangle miss them, and the sign used to come out without any glow."""
        from fivemforge import rage
        from fivemforge.clothing import images

        def neon(x, y):
            return (255, 40, 160) if x % 64 < 5 and 16 < y < 112 else (0, 0, 0)

        def wall(x, y):
            return 150, 140, 130
        base, lit = {"baseColorTexture": {"index": 0}}, {"emissiveTexture": {"index": 1}}
        mesh = signs(self.dir / "sign.glb", [
            {"name": "sign", "pbrMetallicRoughness": base, **lit, "emissiveFactor": [1, 1, 1]},
            {"name": "bare", **lit, "emissiveFactor": [1, 1, 1]},
            {"name": "forgotten", "pbrMetallicRoughness": base, **lit},
            {"name": "screen", "pbrMetallicRoughness": base, "emissiveTexture": {"index": 0}, "emissiveFactor": [1, 1, 1]},
            {"name": "poster", "pbrMetallicRoughness": {"baseColorTexture": {"index": 2}}, "emissiveFactor": [1, 1, 1]}],
            [picture(256, 128, wall), picture(256, 128, neon), picture(512, 256, lambda x, y: (200, 30, 30) if x < 256 else (20, 30, 200))])
        r = run("map", "prop", mesh, "--name", "abc_sign", "--out", self.dir / "abc_signs", code=0)
        shaders = r["materials"]
        self.assertEqual((shaders["sign"], shaders["sign (glow)"], shaders["bare (glow)"], shaders["screen (lit)"]),
                         ("default", "emissive_alpha", "emissive_alpha", "emissive"))
        self.assertFalse([k for k in shaders if k.startswith("forgotten (")])
        self.assertTrue(any("forgotten" in n and "emissiveFactor" in n for n in r["notes"]), r["notes"])
        self.assertEqual(set(r["textures"].values()), {"256x128", "512x256", "16x16"} | set(r["textures"].values()) & {"32x32"})
        rage.to_xml(self.dir / "abc_signs/stream/abc_sign.ydr", self.dir / "x/abc_sign.ydr.xml")
        big = max((images.load(f) for f in (self.dir / "x").rglob("*.dds")), key=lambda i: i.width)
        left, right = (big.data[(100 * big.width + x) * 4:][:3] for x in (50, 460))
        self.assertTrue(left[0] > 150 > left[2] and right[2] > 150 > right[0], "a poster without an emissiveTexture became a white plate")
        self.assertEqual(r["read_back"], "no findings")

    def test_a_glb_becomes_a_prop(self):
        from fivemforge import rage
        out = self.dir / "abc_props"
        r = run("map", "prop", glb(self.dir / "crate.glb"), "--name", "abc_crate", "--height", "2", "--dynamic", "--material", "wood_solid_medium",
                "--out", out, code=0)
        self.assertEqual((r["size"], r["triangles"]["High"], r["read_back"]), ([2.0, 2.8, 2.0], 24, "no findings"))
        a = meta.load(out / "stream/abc_crate.ytyp")["archetypes"][0]
        self.assertTrue(near(a["bbMin"], (-1, -1.8 + 0.4, 0), 0.41), a["bbMin"])
        self.assertAlmostEqual(a["bbMin"][2], 0, places=2)
        self.assertEqual((meta.name_hash(a["physicsDictionary"]), a["flags"] & (1 << 17)), (joaat("abc_crate"), 1 << 17))
        rage.to_xml(out / "stream/abc_crate.ydr", self.dir / "abc_crate.ydr.xml")
        text = (self.dir / "abc_crate.ydr.xml").read_text(encoding="utf-8")
        self.assertIn("<Bounds type=\"Composite\"", text)
        low, high = a["bbMin"], a["bbMax"]
        middle = (low[1] + high[1]) / 2
        nose = [v for v in self.vertices(text) if v[2] > 0.7 and v[2] < 1.3]
        self.assertTrue(nose and all(v[1] < middle for v in nose), "the front of a glTF looks to -Y")
        self.assertEqual(run("check", out, code=0)["findings"], [])

    @staticmethod
    def vertices(text):
        import xml.etree.ElementTree as ET
        rows = ET.fromstring(text.lstrip("\ufeff")).find("DrawableModelsHigh").iter("VertexBuffer")
        return [tuple(map(float, line.split()[:3])) for v in rows for line in v.findtext("Data").strip().splitlines()]

    def test_textures_keep_their_shape(self):
        from fivemforge.maps.props import texture_size
        for size, limit, out in (((1024, 512), 1024, [1024, 512]), ((2048, 1024), 1024, [1024, 512]), ((1024, 512), 512, [512, 256]),
                                 ((900, 900), 1024, [1024, 1024]), ((2000, 16), 1024, [1024, 8]), ((4096, 1), 256, [256, 4])):
            with self.subTest(size=size, limit=limit):
                self.assertEqual(texture_size(size, limit), out)

    def test_bad_options(self):
        mesh = glb(self.dir / "crate.glb")
        for more, words in ((["--material", "cheese"], "CHEESE"), (["--name", "!!!"], "name"), (["--scale", "0"], "above 0"),
                            (["--lods", "9"], "1 to 4")):
            with self.subTest(more):
                r = run("map", "prop", mesh, "--out", self.dir / "out", *more, code=2)
                self.assertIn(words, r["error"] + r["fix"])


class Templates(Temp):
    def make(self, kind):
        run("new", kind, f"abc_{kind}", "--in", self.dir, code=0)
        return self.dir / f"abc_{kind}"

    @needs("rage")
    def test_the_interior_builds_in_place(self):
        path = self.make("mlo")
        fresh = (path / "shared/interior.lua").read_text(encoding="utf-8")
        r = run("map", "mlo", path / "interior.json", "--out", path, code=0)
        self.assertEqual((r["read_back"], r.get("notes"), r.get("unknown_models")), ("no findings", None, None))
        self.assertEqual((path / "shared/interior.lua").read_text(encoding="utf-8"), fresh,
                         "the template's shared/interior.lua is what the builder writes for its interior.json")
        self.assertEqual(run("check", path, code=0)["findings"], [])

    @needs("rage")
    def test_the_map_builds_in_place(self):
        path = self.make("map")
        r = run("map", "build", path / "map.json", "--out", path, code=0)
        self.assertEqual((r["read_back"], r.get("unknown_models")), ("no findings", None))
        self.assertEqual(run("check", path, code=0)["findings"], [])

    @needs("sim")
    def test_specs_pass(self):
        for kind in ("mlo", "prop"):
            with self.subTest(kind):
                path = self.make(kind)
                self.assertEqual(run("check", path, "--edition", "both", code=0)["findings"], [])
                self.assertGreaterEqual(run("test", path, code=0)["passed"], 3)


if __name__ == "__main__":
    unittest.main()

"""Taking volumes out of models, collision and occluders, on small buildings drawn here."""
import json
import math
import random
import sys
import unittest
import xml.etree.ElementTree as ET
from unittest import mock

from support import ROOT, Temp, needs, run

sys.path.insert(0, str(ROOT / "src"))
from fivemforge import data, place
from fivemforge.maps import bounds, carve, cutmodel, cutsolid, drawable, geo, meta, occluders, rays, twins
from fivemforge.util import ForgeError

BRICK = drawable.Shader.of("default", {"DiffuseSampler": "abc_brick"})
DIRT = drawable.Shader.of("alpha", {"DiffuseSampler": "abc_dirt"})
SIZE = (10.0, 6.0, 4.0)
TURN = 33.0
AT = (100.0, -200.0, 30.0)


def house(levels=("High", "Medium")) -> ET.Element:
    """A house without a floor: four walls of two halves each and a roof, a layer of dirt over the front."""
    x, y, z = SIZE
    d = drawable.Drawable("abc_house")
    for level in levels:
        mesh = d.mesh(level)
        for a, b in (((0, 0), (x, 0)), ((x, 0), (x, y)), ((x, y), (0, y)), ((0, y), (0, 0))):
            for lo, hi in ((0, z / 2), (z / 2, z)):
                mesh.polygon([(*a, lo), (*b, lo), (*b, hi), (*a, hi)], [(0, 1), (1, 1), (1, 0), (0, 0)], BRICK)
        mesh.polygon([(0, 0, z), (x, 0, z), (x, y, z), (0, y, z)], [(0, 1), (1, 1), (1, 0), (0, 0)], BRICK)
        mesh.polygon([(2, -0.01, 0), (8, -0.01, 0), (8, -0.01, 3), (2, -0.01, 3)], [(0, 1), (1, 1), (1, 0), (0, 0)], DIRT)
    return ET.fromstring(d.to_xml())


def turned(deg: float):
    return geo.from_euler(0, 0, deg)


def door(turn: float = TURN, at=AT) -> tuple[carve.Frame, cutmodel.Job]:
    """A doorway in the middle of the front of the house that stands at `at`; the front looks along -y of the model."""
    q = turned(turn)
    frame = carve.Frame(geo.add(at, geo.rotate(q, (5.0, 0.0, 0.0))), 180.0 + turn)
    return frame, cutmodel.Job(frame.block(-0.7, 0.7, -1.0, 0.4, 0.005, 2.3), carve.Plane(frame.out, geo.dot(frame.out, frame.world(0, -0.15, 0))))


def placed(root, turn: float = TURN, at=AT, level: str = "High"):
    q = turned(turn)
    return [(tuple(geo.add(at, geo.rotate(q, p)) for p in t), opaque) for t, opaque in cutmodel.surfaces(root, level=level)]


def through(frame, triangles, half: float = 0.6, top: float = 2.2) -> list:
    """What stops somebody on the way through the doorway."""
    tree, out = rays.Tree(triangles), []
    for x in (-half, 0.0, half):
        for z in (0.1, 1.0, top):
            out += tree.all(frame.world(x, 1.0, z), geo.scale(frame.out, -1), 2.0)
    return out


class Planes(unittest.TestCase):
    def test_what_stays_and_what_goes_is_the_whole(self):
        random.seed(3)
        hole = carve.Frame((1.0, 2.0, 0.0), 47.0).block(-1, 1, -1, 1, 0, 2)
        for _ in range(200):
            t = [tuple(random.uniform(-3, 5) for _ in range(3)) for _ in range(3)]
            pieces, gone = carve.subtract(t, hole)
            self.assertAlmostEqual(carve.area(t), sum(map(carve.area, pieces)) + (carve.area(gone) if gone else 0), places=6)
            for piece in pieces:
                mid = tuple(sum(p[k] for p in piece) / len(piece) for k in range(3))
                self.assertFalse(hole.holds(mid, -1e-6))

    def test_a_frame_reads_like_somebody_in_front_of_the_wall(self):
        f = carve.Frame((0.0, 0.0, 0.0), 0.0)  # who walks out looks north, who looks at the wall looks south and has the west at the right hand
        self.assertEqual([round(c, 6) for c in f.world(1, 2, 3)], [-1.0, 2.0, 3.0])
        self.assertEqual([round(c, 6) for c in carve.Frame((5, 5, 5), 211.0).local(carve.Frame((5, 5, 5), 211.0).world(1, 2, 3))], [1.0, 2.0, 3.0])

    def test_a_prism_takes_an_outline_in_either_direction(self):
        for outline in (((0, 0), (4, 0), (4, 3), (0, 3)), ((0, 3), (4, 3), (4, 0), (0, 0))):
            v = carve.prism(outline, 1.0, 2.0)
            self.assertTrue(v.holds((2, 1, 1.5)))
            self.assertFalse(v.holds((5, 1, 1.5)) or v.holds((2, 1, 2.5)))


class Models(unittest.TestCase):
    def test_a_doorway_in_a_turned_house(self):
        root, (frame, job) = house(), door()
        self.assertTrue(through(frame, placed(root)))
        done = cutmodel.cut(root, [job.within(AT, turned(TURN))])
        self.assertEqual(sorted(done["levels"]), ["High", "Medium"], "a hole in one level only closes again when somebody steps back")
        for level in done["levels"]:
            self.assertEqual(through(frame, placed(root, level=level)), [])
        self.assertAlmostEqual(done["area"], 2 * 1.4 * 2.295, places=1, msg="wall and dirt")
        walls = rays.Tree(placed(root))
        for x, z in ((-0.9, 1.0), (0.9, 1.0), (0.0, 2.5)):
            self.assertIsNotNone(walls.first(frame.world(x, 1.0, z), geo.scale(frame.out, -1), 1.5), "the wall beside the doorway stays")

    def test_the_sides_of_the_hole_are_closed_up_to_the_interior(self):
        root, (frame, job) = house(), door()
        cutmodel.cut(root, [job.within(AT, turned(TURN))])
        tree, middle = rays.Tree(placed(root)), frame.world(0, -0.07, 1.0)
        for way, far in ((frame.right, 0.7), (geo.scale(frame.right, -1), 0.7), ((0, 0, 1), 1.3), ((0, 0, -1), 0.995)):
            hit = tree.first(middle, way, 3.0)
            self.assertAlmostEqual(hit.distance, far, places=2)
            self.assertLess(geo.dot(hit.normal, way), -0.99, "it looks into the opening")
            self.assertTrue(hit.what, "closed with the wall, not with the dirt on it")
        self.assertIsNone(tree.first(frame.world(0, -0.3, 1.0), frame.right, 1.0), "not beyond the plane of the interior")

    def test_no_edge_is_left_with_a_corner_only_one_side_knows(self):
        """Else a line of single pixels shines through between the triangles."""
        root, (_, job) = house(("High",)), door()
        cutmodel.cut(root, [job.within(AT, turned(TURN))])
        tris = [[tuple(round(c, 4) for c in p) for p in t] for t, opaque in cutmodel.surfaces(root) if opaque]
        points = {p for t in tris for p in t}
        for t in tris:
            for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                for p in points - {a, b}:
                    self.assertIsNone(carve.on_edge(p, a, b), (p, a, b))

    def test_two_openings_and_a_window(self):
        root, (frame, _) = house(), door()
        holes = [frame.block(-3, -2, -1, 0.4, 0.005, 2.2), frame.block(1, 2.5, -1, 0.4, 1.0, 2.0)]
        done = cutmodel.cut(root, [cutmodel.Job(h).within(AT, turned(TURN)) for h in holes])
        self.assertGreater(done["triangles"], 3)
        tree = rays.Tree(placed(root))

        def free(x, z):
            return tree.first(frame.world(x, 1.0, z), geo.scale(frame.out, -1), 2.0) is None
        self.assertEqual([free(-2.5, 1), free(1.7, 1.5), free(1.7, 0.5), free(0, 1)], [True, True, False, False])

    def test_nothing_there_and_everything_there(self):
        root = house()
        before = ET.tostring(root)
        self.assertIsNone(cutmodel.cut(root, [cutmodel.Job(carve.Frame((0, 0, 50), 0).block(-1, 1, -1, 1, 0, 2))]))
        self.assertEqual(before, ET.tostring(root), "a file nothing was cut out of is not touched")
        with self.assertRaises(Exception) as e:
            cutmodel.cut(root, [cutmodel.Job(carve.Frame((5, 3, -5), 0).block(-50, 50, -50, 50, 0, 50))])
        self.assertIn("whole model", str(e.exception))


class Solids(unittest.TestCase):
    def collision(self, *parts) -> ET.Element:
        return ET.fromstring(bounds.to_xml(parts).split("?>", 1)[1])

    def bodies(self) -> ET.Element:
        """The front of the turned house as one box, with a capsule and a cylinder as posts, in one mesh as the game has it."""
        q, m = turned(TURN), bounds.Mesh()

        def spot(p):
            return geo.add(AT, geo.rotate(q, p))
        m.polygon([spot(p) for p in ((0, -3, 0), (10, -3, 0), (10, 0, 0), (0, 0, 0))], bounds.Surface("CONCRETE"))
        m.surfaces.append(bounds.Surface("BRICK"))
        root = self.collision(m)
        vertices, polygons = root.find(".//Vertices"), root.find(".//Polygons")
        c = bounds._vec(root.find(".//Children/Item"), "GeometryCenter")

        def add(p):
            vertices.text += "\n" + ", ".join(f"{a - b:.5f}" for a, b in zip(spot(p), c))
            return str(len(vertices.text.strip().split("\n")) - 1)
        corners = [(0, 0, 0), (10, 0, 4), (10, 6, 0), (0, 6, 4)]
        ET.SubElement(polygons, "Box", {"m": "1", **{f"v{i + 1}": add(p) for i, p in enumerate(corners)}})
        ET.SubElement(polygons, "Capsule", {"m": "1", "v1": add((5.2, -0.1, 0.4)), "v2": add((5.2, -0.1, 2.0)), "radius": "0.1"})
        ET.SubElement(polygons, "Cylinder", {"m": "1", "v1": add((9.0, -0.2, 0.0)), "v2": add((9.0, -0.2, 2.0)), "radius": "0.1"})
        item = root.find(".//Children/Item")
        item.find("BoxMin").attrib.update(x="80", y="-230", z="29")
        item.find("BoxMax").attrib.update(x="130", y="-180", z="35")
        return root

    def test_a_body_becomes_a_surface_with_a_hole(self):
        root, (frame, job) = self.bodies(), door()
        self.assertTrue(through(frame, cutsolid.skins(root)))
        done = cutsolid.cut(root, [job])
        self.assertEqual(done["solids"], 2, "the box and the capsule; the cylinder is not in the way")
        skins = list(cutsolid.skins(root))
        self.assertEqual(through(frame, skins), [])
        self.assertEqual([p.tag for p in root.find(".//Polygons") if p.tag != "Triangle"], ["Cylinder"])
        tree = rays.Tree(skins)
        self.assertEqual(tree.first(frame.world(1.5, 1.0, 1.0), geo.scale(frame.out, -1), 2.0).what, bounds.material_id("BRICK"), "the wall keeps its material")
        self.assertEqual(tree.first(frame.world(0, 1.0, 1.0), (0, 0, -1), 2.0).what, bounds.material_id("CONCRETE"))
        self.assertIsNotNone(tree.first(frame.world(0, -0.07, 1.0), frame.right, 1.0), "the sides of the hole are solid too")

    def test_a_part_that_is_a_box_itself_and_stands_turned(self):
        root = self.collision(bounds.Box((0, 0, 0), (4, 1, 3), bounds.Surface("WOOD_SOLID_MEDIUM"), rotation=turned(20)))
        f = carve.Frame((2, 0.5, 0), 180 + 20)
        self.assertTrue(through(f, cutsolid.skins(root)))
        done = cutsolid.cut(root, [cutmodel.Job(f.block(-0.7, 0.7, -2, 2, 0.0, 2.3))])
        self.assertEqual(done["solids"], 1)
        self.assertEqual(through(f, cutsolid.skins(root)), [])
        self.assertEqual({m for _, m in cutsolid.skins(root)}, {bounds.material_id("WOOD_SOLID_MEDIUM")})

    def test_a_volume_within_a_body_opens_it(self):
        """No surface of the body lies in the volume, and still nobody could stand there."""
        root = self.collision(bounds.Box((0, 0, 0), (9, 9, 9)))
        self.assertEqual(cutsolid.cut(root, [cutmodel.Job(carve.Frame((4, 4, 4), 0).block(-1, 1, -1, 1, 0, 1))])["solids"], 1)

    def test_nothing_in_the_way(self):
        root = self.bodies()
        before = ET.tostring(root)
        self.assertIsNone(cutsolid.cut(root, [cutmodel.Job(carve.Frame((0, 0, 0), 0).block(-1, 1, -1, 1, 0, 2))]))
        self.assertEqual(before, ET.tostring(root))


class Occluders(unittest.TestCase):
    def test_a_box_is_parted_around_a_doorway_and_never_grows(self):
        random.seed(1)
        old = occluders.box((100, 200, 30), (20, 10, 8), 30)
        self.assertEqual([round(c, 2) for c in occluders.frame(old)[2]], [0.87, 0.5, 0.0])
        was, hole = occluders.volume(old), carve.Frame((100, 200, 26), 120).block(-2, 2, -3, 30, 0, 3)
        m = {"boxOccluders": [old, occluders.box((500, 0, 0), (9, 9, 9))], "occludeModels": []}
        done = occluders.clear(m, [hole])
        self.assertEqual((done["boxes"], done["left"]), (1, 4))
        self.assertEqual(len(m["boxOccluders"]), 5, "the far one stays")
        new = [occluders.volume(b) for b in m["boxOccluders"][:-1]] + [occluders.volume(m["boxOccluders"][-1])]
        for _ in range(4000):
            p = tuple(random.uniform(a - 1, b + 1) for a, b in zip(*was.box()))
            if any(v.holds(p) for v in new):
                self.assertTrue(was.holds(p, 1e-6) and not hole.holds(p, -1e-6), p)
        self.assertEqual(occluders.found(m, [hole]), ([], []))
        self.assertIsNone(occluders.clear(m, [hole]), "a second time there is nothing to do")

    def test_a_model_loses_the_triangles_in_the_way(self):
        wall = [((0, 0, 0), (10, 0, 0), (10, 0, 5)), ((0, 0, 0), (10, 0, 5), (0, 0, 5))]
        m = {"boxOccluders": [], "occludeModels": [occluders.model(wall), occluders.model(wall, flags=1)]}
        self.assertEqual(occluders.triangles(m["occludeModels"][0]), [tuple(tuple(map(float, p)) for p in t) for t in wall])
        done = occluders.clear(m, [carve.Frame((5, 0, 0), 180).block(-1, 1, -1, 1, 0, 2.5)])
        self.assertEqual(done["models"], 1, "the other one hides only water")
        left = sum(carve.area(list(t)) for t in occluders.triangles(m["occludeModels"][0]))
        self.assertAlmostEqual(left, 50 - 5, places=1)
        with self.assertRaises(ForgeError):
            occluders.model([((i, 0, 0), (i, 1, 0), (i, 0, 1)) for i in range(100)])

    def test_the_binary_reader_gives_the_same_fields(self):
        m = meta.new("CMapData", name="abc_occl", contentFlags=32, boxOccluders=[occluders.box((1, 2, 3), (4, 5, 6), 90)],
                     occludeModels=[occluders.model([((0, 0, 0), (9, 0, 0), (9, 0, 9))])])
        back = meta.from_xml(meta.to_xml(m))
        self.assertEqual("".join(back["occludeModels"][0]["verts"].split()), "".join(m["occludeModels"][0]["verts"].split()))
        self.assertEqual([r.get("size") for r in occluders.listing(back)], [[4.0, 5.0, 6.0], None])


class Twins(unittest.TestCase):
    def test_names(self):
        self.assertEqual(twins.split("hi@hei_abc_01"), ("hei_", "hi@abc_01"))
        self.assertEqual(twins.join("lr_", "hi@abc_01"), "hi@lr_abc_01")
        there = {"abc", "hei_abc", "lr_abc", "xyz"}.__contains__
        self.assertEqual(twins.copies("ymap", "hei_abc", there), ["abc", "hei_abc", "lr_abc"])
        self.assertEqual(twins.copies("ymap", "nowhere", there), [])

    def test_a_change_counts_when_it_is_in_the_newest_copy(self):
        names = {"abc", "hei_abc", "lr_abc", "xyz"}
        with mock.patch.object(twins.models, "vanilla", lambda kind, n: n in names):
            self.assertEqual(twins.missing("ymap", ["abc", "xyz", "own"]), {"abc": ["hei_abc", "lr_abc"]})
            self.assertEqual(twins.missing("ymap", ["hei_abc"]), {"hei_abc": ["lr_abc"]})
            self.assertEqual(twins.missing("ymap", ["abc", "lr_abc"]), {})

    def test_the_place_lookup_takes_the_newest(self):
        box = [0, 0, 0, 1, 1, 1]
        found = {"ymap": {"abc": box, "hei_abc": box, "lr_abc": box, "xyz": box, "far": [9, 9, 9, 10, 10, 10]}}
        with mock.patch.object(place, "_boxes", lambda _: found), mock.patch.object(place, "_home", lambda: None):
            self.assertEqual(place._touching("ymap", (0, 0, 0), (1, 1, 1)), ["lr_abc", "xyz"])


class Tables(unittest.TestCase):
    def test_the_tables_of_interiors_answer(self):
        for name in ("map-twins", "interior-problems", "interior-budgets", "interior-rules", "light-flags", "light-types", "bound-types"):
            with self.subTest(name):
                self.assertTrue(data.table(name).rows)
        self.assertIn("lr_", json.dumps(run("data", "map-twins", code=0)))


class Merging(Temp):
    @needs("rage")
    def test_out_with_a_server_folder_merges_every_ymap_or_says_why_not(self):
        def edited(gone):
            rows = [meta.new("CEntityDef", archetypeName="prop_bench_01a", guid=i, position=(float(i), 0.0, 0.0), rotation=(0.0, 0.0, 0.0, 1.0), parentIndex=-1,
                             lodDist=50.0, lodLevel="LODTYPES_DEPTH_ORPHANHD") for i in range(4) if i != gone]
            return meta.to_xml(meta.new("CMapData", name="vb_38", contentFlags=1, entities=rows, streamingExtentsMin=(-99.0,) * 3, streamingExtentsMax=(99.0,) * 3))
        for n, gone in (("abc_a", 1), ("abc_b", 2)):
            self.resource(n, {"stream/vb_38.ymap": edited(gone)}, "this_is_a_map 'yes'")
        game = self.write("game/vb_38.ymap", edited(None))
        with mock.patch("fivemforge.vanilla.ready", lambda: True), mock.patch.object(place, "extract", lambda kind, names: {"vb_38": game}):
            r = run("map", "merge", self.dir, "--out", self.dir / "abc_merged", "--xml", self.dir / "xml", code=0)
        self.assertEqual([m["ymap"] for m in r["merged"]], ["vb_38.ymap"])
        self.assertEqual(r["merged"][0]["delete_from"], ["abc_a", "abc_b"])
        left = meta.load(self.dir / "xml" / "vb_38.ymap.xml")["entities"]
        self.assertEqual([e["position"][0] for e in left], [0.0, 3.0], "what either of them removed is gone")
        (self.dir / "abc_b" / "stream" / "vb_38.ymap").unlink()
        r = run("map", "merge", self.dir / "abc_a", self.dir / "abc_b", "--out", self.dir / "abc_more", code=2)
        self.assertIn("nothing to merge", r["error"])

    @needs("rage")
    def test_the_ymap_of_a_prop_is_found_in_the_game(self):
        e = meta.new("CEntityDef", archetypeName="prop_bench_01a", position=(5.0, 5.0, 5.0), rotation=(0.0, 0.0, 0.0, 1.0), parentIndex=-1, lodLevel="LODTYPES_DEPTH_ORPHANHD")
        files = {n: self.write(f"{n}.ymap", meta.to_xml(meta.new("CMapData", name=n, contentFlags=1, entities=rows)))
                 for n, rows in (("abc", [e]), ("hei_abc", [e]), ("xyz", []))}
        spec = self.write("spec.json", json.dumps({"name": "abc_gone", "vanilla": "auto", "remove": [{"model": "prop_bench_01a", "at": [5, 5, 5]}]}))
        box = [0, 0, 0, 9, 9, 9]
        with mock.patch.object(place, "_boxes", lambda _: {"ymap": dict.fromkeys(files, box)}), mock.patch.object(place, "_home", lambda: None), \
                mock.patch.object(place, "extract", lambda kind, names: {n: files[n] for n in names}), mock.patch("fivemforge.vanilla.ready", lambda: True):
            r = run("map", "build", spec, "--out", self.dir / "abc_gone")
        self.assertEqual(r.get("removed"), {"by_script": 0, "in_ymap": 1}, r)
        streamed = sorted(p.name for p in (self.dir / "abc_gone" / "stream").glob("*.ymap"))
        self.assertEqual(streamed, ["abc.ymap", "hei_abc.ymap"], "in every copy the game has, and not in the map that never had it")


class Rays(unittest.TestCase):
    def test_against_trying_every_triangle(self):
        random.seed(5)
        tris = [(tuple(tuple(random.uniform(-9, 9) for _ in range(3)) for _ in range(3)), i) for i in range(300)]
        tree, single = rays.Tree(tris), [rays.Tree([t]) for t in tris]
        for _ in range(60):
            eye, way = tuple(random.uniform(-9, 9) for _ in range(3)), geo.unit(tuple(random.uniform(-1, 1) for _ in range(3)))
            near = min((h for t in single if (h := t.first(eye, way))), key=lambda h: h.distance, default=None)
            got = tree.first(eye, way)
            self.assertEqual(near and near.what, got and got.what)
        self.assertIsNone(rays.Tree([]).first((0, 0, 0), (1, 0, 0)))
        self.assertIsNone(tree.between((0, 0, 0), (0, 0, 0)))
        self.assertTrue(math.isclose(geo.length(way), 1.0))


if __name__ == "__main__":
    unittest.main()

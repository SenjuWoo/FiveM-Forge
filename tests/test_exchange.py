"""asset export, import and change: a model out of the game's format into a 3D program and back."""
import json
import math
import struct
import unittest
from pathlib import Path

from support import Temp, needs, run
from test_assets import Built

from fivemforge import rage
from fivemforge.assets import change, glb
from fivemforge.assets.mesh import Model
from fivemforge.clothing import images as pixels
from fivemforge.maps import meta
from fivemforge.util import ForgeError

SQUARE = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)]


def square(path, **place):
    doc = glb.Doc()
    part = doc.primitive({"POSITION": SQUARE, "NORMAL": [(0.0, 0.0, 1.0)] * 4, "TEXCOORD_0": [(0.0, 0.0)] * 4}, [0, 1, 2, 0, 2, 3], doc.material("a"))
    doc.save(path, [doc.node("crate", mesh=doc.mesh("crate", [part]), **place)])
    return path


def bend(path, move):
    """Changes the places of all vertices in the .glb itself: move((x, y, z)) -> (x, y, z)."""
    raw = bytearray(path.read_bytes())
    size = struct.unpack("<I", raw[12:16])[0]
    doc, start = json.loads(raw[20:20 + size]), 28 + size
    for i in {p["attributes"]["POSITION"] for m in doc["meshes"] for p in m["primitives"]}:
        a = doc["accessors"][i]
        at = start + doc["bufferViews"][a["bufferView"]]["byteOffset"]
        for k in range(a["count"]):
            struct.pack_into("<3f", raw, at + 12 * k, *move(struct.unpack_from("<3f", raw, at + 12 * k)))
    path.write_bytes(raw)


class Glb(Temp):
    def test_what_is_written_is_read(self):
        scene = glb.read(square(self.dir / "a.glb", t=(0.0, 0.0, 2.0), s=(2.0, 1.0, 1.0)))
        self.assertEqual(scene.meshes[0].points, [(0, 0, 2), (2, 0, 2), (2, 1, 2), (0, 1, 2)])
        self.assertEqual((scene.meshes[0].triangles, scene.materials[0]["name"]), ([0, 1, 2, 0, 2, 3], "a"))

    def test_a_mirrored_object_keeps_its_front(self):
        self.assertEqual(glb.read(square(self.dir / "a.glb", s=(-1.0, 1.0, 1.0))).meshes[0].triangles, [0, 2, 1, 0, 3, 2])

    def test_axes_and_back(self):
        self.assertEqual(glb.to_game(glb.to_gltf((1, 2, 3))), (1, 2, 3))
        self.assertEqual(glb.to_gltf((0, 0, 1)), (0, 1, 0))

    def test_inverse(self):
        m = glb.matrix((1, 2, 3), (0, 0, math.sin(0.3), math.cos(0.3)), (2, 1, 0.5))
        for a, b in zip(glb.times(m, glb.inverse(m)), glb.matrix()):
            self.assertAlmostEqual(a, b, 9)

    def test_broken_files_are_named(self):
        good = square(self.dir / "a.glb").read_bytes()
        for raw, said in ((b"", "no glTF"), (b"glTF", "ends too early"), (good[:200], "ends too early"), (b"{}", "no glTF"), (b"[1]", "no glTF"),
                          (b'{"asset":{},"nodes":[{"children":[1]},{"children":[0]}]}', "ring"),
                          (b'{"asset":{},"extensionsRequired":["KHR_draco_mesh_compression"]}', "compressed"),
                          (b'{"asset":{},"nodes":[{"mesh":4}]}', "damaged")):
            f = self.dir / "b.glb"
            f.write_bytes(raw)
            with self.assertRaises(ForgeError) as e:
                glb.read(f)
            self.assertIn(said, str(e.exception))


@needs("rage", "texconv")
class RoundTrip(Built):
    def setUp(self):
        super().setUp()
        self.file = self.crate(self.dir / "in" / "abc_crate.ydr")
        self.folder = self.dir / "my crate ä [1]"
        self.export = run("asset", "export", self.file, "--out", self.folder, code=0)

    def lines(self, path) -> list:
        self.count = getattr(self, "count", 0) + 1
        m = Model.open(path, self.dir / "xml" / str(self.count))
        return [line for g in m.groups.values() for x in g.geometries for line in x.lines]

    def test_the_folder_holds_what_the_answer_says(self):
        self.assertTrue((self.folder / "abc_crate.glb").is_file())
        self.assertTrue((self.folder / "textures" / "abc_crate_d.png").is_file())
        self.assertEqual((self.folder / "original" / "abc_crate.ydr").read_bytes(), self.file.read_bytes())
        self.assertIn("asset import", self.export["next"])

    def test_nothing_changed_is_said(self):
        self.assertIn("nothing", run("asset", "import", self.folder, "--out", self.dir / "o", code=2)["error"])

    def test_a_moved_side_comes_back_and_the_rest_stays_to_the_last_digit(self):
        bend(self.folder / "abc_crate.glb", lambda p: (p[0] * 1.25, *p[1:]) if p[1] > 0.5 else p)
        r = run("asset", "import", self.folder, "--out", self.dir / "o", code=0)
        old, new = self.lines(self.file), self.lines(r["file"])
        self.assertEqual(len(old), len(new))
        low = [x for x in old if float(x.split()[2]) < 0.5]
        self.assertTrue(low and set(low) <= set(new))
        self.assertAlmostEqual(max(float(x.split()[0]) for x in new), 0.5, 4)
        self.assertIn("the .ytyp that names it needs the new size", " ".join(r["notes"]))

    def test_a_painted_picture_comes_back_and_the_mesh_stays(self):
        pixels.blank(64, 64, (200, 20, 20, 255)).save(self.folder / "textures" / "abc_crate_d.png")
        r = run("asset", "import", self.folder, "--out", self.dir / "o", code=0)
        self.assertEqual(self.lines(self.file), self.lines(r["file"]))
        rage.get_textures(r["file"], self.dir / "t")
        img = pixels.load(next((self.dir / "t").rglob("*.dds")))
        self.assertGreater(img.data[0], 180)
        self.assertLess(img.data[1], 40)

    def test_files_of_others_stay(self):
        bend(self.folder / "abc_crate.glb", lambda p: (p[0] * 1.2, *p[1:]))
        before = self.file.read_bytes()
        self.assertIn("exists", run("asset", "import", self.folder, "--out", self.file, code=2)["error"])
        self.assertEqual(self.file.read_bytes(), before)
        r = run("asset", "import", self.folder, "--out", self.file, "--force", code=0)
        self.assertNotEqual(self.file.read_bytes(), before)
        self.assertEqual(Path(r["old_file_kept"][0]).read_bytes(), before)
        mine = self.write("mine/notes.txt", "keep")
        run("asset", "export", self.file, "--out", mine.parent, "--force", code=2)
        self.assertEqual(mine.read_text(), "keep")

    def test_a_folder_that_is_no_export(self):
        self.assertIn("asset export", run("asset", "import", self.dir, "--out", self.dir / "o", code=2)["next"])

    def test_enhanced_stays_enhanced(self):
        gen9 = self.crate(self.dir / "g9" / "abc_crate.ydr", gen9=True)
        r = run("asset", "change", gen9, "--scale", 2, "--out", self.dir / "o", code=0)
        self.assertEqual(rage.header(r["file"])["edition"], "enhanced")


@needs("rage")
class Change(Built):
    def setUp(self):
        super().setUp()
        self.file = self.crate(self.dir / "in" / "abc_crate.ydr")

    def test_size_and_collision_go_together(self):
        r = run("asset", "change", self.file, "--size-m", "1.6,0,1.6", "--out", self.dir / "o", code=0)
        self.assertEqual(r["size_m"]["now"], [1.6, 0.8, 1.6])
        was, now = (Model.open(f, self.dir / str(i)).root.find("Bounds/BoxMax") for i, f in enumerate((self.file, r["file"])))
        self.assertAlmostEqual(float(now.get("x")) / float(was.get("x")), 2.0, 3)
        self.assertAlmostEqual(float(now.get("y")) / float(was.get("y")), 1.0, 3)

    def test_nonsense_is_refused_with_a_way_on(self):
        for args, said in (((), "nothing to change"), (("--scale", "big"), "--scale"), (("--scale", "0"), "out of range"), (("--scale", "nan"), "--scale"),
                           (("--move", "1,2"), "--move"), (("--remove", "wheel"), "no part"), (("--remove", "abc_crate_d"), "all of it"),
                           (("--grow", "5000"), "--grow")):
            r = run("asset", "change", self.file, *args, "--out", self.dir / "o", code=2)
            self.assertIn(said, r["error"])
            self.assertTrue(r["fix"])
        self.assertFalse((self.dir / "o").exists())

    def test_the_old_file_stays(self):
        before = self.file.read_bytes()
        run("asset", "change", self.file, "--scale", 2, "--out", self.file, code=2)
        self.assertEqual(self.file.read_bytes(), before)

    def test_mirrored_faces_still_look_outwards(self):
        r = run("asset", "change", self.file, "--mirror", "--out", self.dir / "o", code=0)
        g = next(iter(Model.open(r["file"], self.dir / "x").groups.values()))
        s = g.surface(g.shaders()[0])
        for i in range(0, len(s.triangles), 3):
            a, b, c = (s.points[k] for k in s.triangles[i:i + 3])
            u, v = [x - y for x, y in zip(b, a)], [x - y for x, y in zip(c, a)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            self.assertGreater(sum(x * y for x, y in zip(n, s.normals[s.triangles[i]])), 0)

    def test_numbers(self):
        self.assertEqual(change.numbers("0.6x0.6x1", "size-m"), [0.6, 0.6, 1.0])


@needs("rage", "blender")
class Programs(Built):
    def test_each_program_brings_the_same_mesh(self):
        file = self.crate(self.dir / "in" / "abc_crate.ydr")
        for kind in ("fbx", "blend", "obj"):
            folder = self.dir / kind
            run("asset", "export", file, "--as", kind, "--out", folder, code=0)
            r = run("asset", "import", folder / f"abc_crate.{kind}", "--out", self.dir / "o", code=2)
            self.assertIn("nothing", r["error"], kind)


@needs("blender", "rage")
class Resource(Temp):
    def test_the_type_file_grows_with_its_model(self):
        crate = square(self.dir / "crate.glb")
        home = self.dir / "abc [x]"
        run("map", "prop", str(crate), "--name", "abc_crate", "--out", str(home))
        types, model = home / "stream" / "abc_crate.ytyp", home / "stream" / "abc_crate.ydr"
        old = types.read_bytes()
        run("asset", "change", str(model), "--scale", "1.5", "--out", str(self.dir / "elsewhere.ydr"))
        self.assertEqual(types.read_bytes(), old)
        got = run("asset", "change", str(model), "--scale", "1.5", "--out", str(model), "--force")
        self.assertIn("abc_crate.ytyp has the new size", " ".join(got["notes"]))
        self.assertAlmostEqual(meta.load(types)["archetypes"][0]["bbMax"][0], 0.75, 3)
        self.assertEqual((home / ".forge" / "before" / "abc_crate-1.ytyp").read_bytes(), old)
        self.assertNotIn("ytyp", " ".join(f["message"] for f in run("asset", "check", str(home))["findings"]))


if __name__ == "__main__":
    unittest.main()

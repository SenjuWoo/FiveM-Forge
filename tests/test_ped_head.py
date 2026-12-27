"""Freemode head components. The model and texture fixtures are made here without game files."""

import json
from pathlib import Path
from unittest import mock

from support import Temp, needs, run

from fivemforge.clothing import head, images, names, pack, rsc
from fivemforge.util import ForgeError


class PedHeadTests(Temp):
    def test_invalid_input_before_build(self):
        source = self.write("face.png", "not a picture")
        out = self.dir / "new"
        for options in ({"name": "../escape"}, {"name": "work"}, {"size": 0}, {"move": (1, 0, 0)}, {"turn": "90"}, {"scale": float("nan")}):
            with self.subTest(options=options), self.assertRaises(ForgeError):
                head.make(source, "male", out, **options)
        with self.assertRaises(ForgeError):
            head.make(self.write("face.txt", ""), "male", out)
        with self.assertRaises(ForgeError):
            head.make(source, "unknown", out)
        self.assertFalse(out.exists())

    def test_image_needs_indexed_base(self):
        with mock.patch.object(head.vanilla, "ready", return_value=False), self.assertRaises(ForgeError) as error:
            head.make(self.write("face.png", ""), "female", self.dir / "out")
        self.assertEqual(error.exception.next, "fivemforge vanilla index")

    def check_pack(self, report, gender, name):
        self.assertTrue(report["ok"], report)
        self.assertTrue(Path(report["preview"]).read_bytes().startswith(b"\x89PNG"))
        self.assertEqual(report["checks"]["models"], 1)
        self.assertEqual(report["checks"]["textures"], 1)
        spec = json.loads(Path(report["spec"]).read_text(encoding="utf-8"))
        self.assertEqual(spec["gender"], gender)
        self.assertEqual(spec["packs"], ["./" + name])
        found = pack.read(report["resource"])
        self.assertEqual(len(found.items), 1)
        ped, item = found.items[0]
        self.assertEqual((ped, item.slot, item.raced), (names.PEDS[gender[0]], "head", True))
        self.assertEqual(spec["head"], {"collection": found.collections[0].name, "localIndex": 0, "texture": 0})
        self.assertEqual(item.model.read_bytes(), pack.scan(report["work"]).items[0][1].model.read_bytes())
        self.assertGreater(rsc.textures(item.textures[0])[0].mips, 1)
        return item

    @needs("rage", "texconv", "blender")
    def test_mesh_then_repaint_and_rebuild(self):
        # An asymmetric octahedron in OBJ space. Its point towards the camera is longer.
        source = self.write(
            "head.obj",
            """v -1 0 0
v 1 0 0
v 0 1 0
v 0 -1 0
v 0 0 1.5
v 0 0 -1
vt 0 0
vt 1 0
vt 0.5 1
f 1/1 5/2 3/3
f 5/1 2/2 3/3
f 2/1 6/2 3/3
f 6/1 1/2 3/3
f 5/1 1/2 4/3
f 2/1 5/2 4/3
f 6/1 2/2 4/3
f 1/1 6/2 4/3
""",
        )
        made = head.make(source, "male", self.dir / "out", size=64)
        item = self.check_pack(made, "male", "custom_head")
        self.assertEqual(made["triangles"]["high"], 8)
        self.assertIn("head and neck", made["weights"])
        self.assertGreater(made["bones"], 0)
        png = images.blank(128, 128, (200, 12, 30, 255)).save(self.dir / "face.png")
        with (
            mock.patch.object(head.vanilla, "ready", return_value=True),
            mock.patch.object(head.vanilla, "file", return_value={"at": "base"}) as lookup,
            mock.patch.object(head.place, "fetch", return_value={"base": item.model}),
        ):
            painted = head.make(png, "female", self.dir / "painted", name="rose", size=64)
        lookup.assert_called_once_with("mp_f_freemode_01^head_021_r", "ydd")
        face = self.check_pack(painted, "female", "rose")
        self.assertEqual(face.model.read_bytes(), item.model.read_bytes())
        encoded = images.load(face.textures[0])
        self.assertEqual((encoded.width, encoded.height), (64, 64))
        self.assertGreater(min(encoded.channel(0)), 180)
        self.assertIn("UV", " ".join(painted["limits"]))
        screen = images.load(painted["preview"])
        self.assertGreater(sum(r > 3 * g for r, g in zip(screen.channel(0), screen.channel(1))), 1000)
        rebuilt = run("clothing", "build", painted["work"], "--out", self.dir / "rebuilt", code=0)
        self.assertEqual(rebuilt["collections"][0]["collection"], "rose_f")
        run("clothing", "check", self.dir / "rebuilt", code=0)

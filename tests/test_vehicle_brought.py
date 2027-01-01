"""Cars somebody brings along: names no file format expects, and more triangles than a game wants."""
import math
import unittest
import xml.etree.ElementTree as ET
import zlib
from collections import Counter

from support import needs, run
from test_vehicle_meshes import glb
from test_vehicle_models import OneCar

from fivemforge import rage
from fivemforge.clothing import images as pixels
from fivemforge.clothing import rsc
from fivemforge.vehicles import model

ODD = {b"bonnet\0": b"%^@<#&\0", b"door_dside_r\0": b"a&lt;>\x01r_\"'@\0"}


@needs("rage", "blender", "texconv")
class Names(OneCar):
    def odd(self, source, out):
        """The same model with two bones renamed in the file itself, as makers do who do not want it opened."""
        body = rsc.Resource(source).data
        for old, new in ODD.items():
            self.assertEqual(len(old), len(new))
            self.assertIn(old, body)
            body = body.replace(old, new)
        out.write_bytes(source.read_bytes()[:16] + zlib.compress(body, 9)[2:-4])
        return out

    def test_a_bone_may_be_called_anything(self):
        yft = self.odd(self.car / "stream/abc_cop.yft", self.dir / "odd.yft")
        names = [b["name"] if isinstance(b, dict) else getattr(b, "name", b) for b in model.read(yft).bones]
        self.assertIn("%^@<#&", names)
        xml = self.dir / "odd.yft.xml"
        rage.to_xml(yft, xml, tex=self.dir / "odd")
        rage.to_bin(xml, self.dir / "back.yft", tex=self.dir)
        for name in (b"%^@<#&\0", b"a&lt;>_r_\"'@\0"):    # XML has no place for a control character
            self.assertIn(name, rsc.Resource(self.dir / "back.yft").data)
        made = run("vehicle", "new", "abc_odd", yft, "--like", "police3", "--out", self.dir / "resources")
        self.assertNotIn("internal", str(made.get("error")), made)


def ball(name, material, middle, half, rows, start):
    """A bumpy closed shape: nothing of it is flat, so every triangle taken away can be seen."""
    points, faces = [], []
    for i in range(rows + 1):
        for j in range(rows):
            a, b = math.pi * i / rows, 2 * math.pi * j / rows
            d = (math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a))
            r = 1 + 0.01 * math.sin(17 * a) * math.sin(13 * b)
            points.append([m + h * r * math.copysign(abs(x) ** 0.5, x) for m, h, x in zip(middle, half, d)])
    for i in range(rows):
        for j in range(rows):
            a, b = i * rows + j, i * rows + (j + 1) % rows
            faces.append((a, a + rows, b + rows, b))
    return [f"o {name}", f"usemtl {material}", *(f"v {x:.5f} {z:.5f} {-y:.5f}" for x, y, z in points),
            *("f " + " ".join(str(start + k + 1) for k in f) for f in faces)], len(points)


@needs("rage", "blender", "texconv")
class Triangles(OneCar):
    def test_the_ball_that_shows_bones_is_no_part_of_the_model(self):
        boxes = [((-0.9, -2.2, 0.3), (0.9, 2.2, 0.9), 0),
                 *(((x - 0.1, y - 0.33, 0), (x + 0.1, y + 0.33, 0.66), 1) for x in (-0.85, 0.85) for y in (-1.4, 1.4))]
        wheels, seen = ",".join(f"Object_{i}=wheel" for i in (3, 4, 5, 6)), []
        for bone in (False, True):
            mesh = glb(self.dir / f"car{bone:d}.glb", boxes, [{"name": "carpaint"}, {"name": "tire"}], False, bone=bone)
            r = run("vehicle", "model", mesh, "--parts", wheels, code=0)
            seen.append({k: v for k, v in r.items() if k in ("triangles", "objects", "parts", "size_m", "materials")})
        self.assertEqual(*seen)
        self.assertTrue(seen[0])

    def test_pictures_named_like_those_of_the_game(self):
        """A car out of the game has vehicle_generic_doorshut in it: that picture was taken for the shared one, and the car came back without."""
        boxes = [((-0.9, -2.2, 0.3), (0.9, 2.2, 0.9), 0), ((-0.8, -0.5, 0.4), (0.8, 0.5, 0.8), 1),
                 *(((x - 0.1, y - 0.33, 0), (x + 0.1, y + 0.33, 0.66), 2) for x in (-0.85, 0.85) for y in (-1.4, 1.4))]
        materials = [{"name": "carpaint"}, {"name": "door shuts", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}, {"name": "tire"}]
        png = pixels.blank(8, 8, (90, 90, 90, 255)).save(self.dir / "a.png").read_bytes()
        mesh = glb(self.dir / "car.glb", boxes, materials, False, {"vehicle_generic_doorshut": png})
        run("vehicle", "new", "abc_shut", mesh, "--like", "sultan", "--parts", ",".join(f"Object_{i}=wheel" for i in (4, 5, 6, 7)),
            "--out", self.dir / "resources", code=0)
        car = model.read(self.dir / "resources/abc_shut/stream/abc_shut.yft")
        self.assertIn("vehicle_generic_doorshut", str([s["textures"] for s in car.shaders]))

    def test_paint_and_lining_in_one_piece_stay_together(self):
        """Thinned apart they had cracks of some millimetres between them."""
        body, n = ball("Body", "carpaint", (0, 0, 0.75), (0.9, 2.2, 0.5), 60, 0)
        faces = [i for i, line in enumerate(body) if line.startswith("f ")]
        body.insert(faces[len(faces) // 2], "usemtl interior")
        for k, x, y in (("FL", -0.95, 1.4), ("FR", 0.95, 1.4), ("RL", -0.95, -1.4), ("RR", 0.95, -1.4)):
            more, count = ball(f"Wheel_{k}", "tire", (x, y, 0.33), (0.1, 0.33, 0.33), 12, n)
            body, n = body + more, n + count
        (self.dir / "car.obj").write_text("\n".join(["mtllib car.mtl", *body]) + "\n", "utf-8")
        (self.dir / "car.mtl").write_text("newmtl carpaint\nKd 0.7 0.1 0.1\nnewmtl interior\nKd 0.2 0.2 0.2\nnewmtl tire\nKd 0 0 0\n", "utf-8")
        run("vehicle", "new", "abc_one", self.dir / "car.obj", "--like", "sultan", "--triangles", 3000, "--out", self.dir / "resources", code=0)
        rage.to_xml(self.dir / "resources/abc_one/stream/abc_one_hi.yft", self.dir / "hi.yft.xml")
        edges = Counter()
        for g in ET.parse(self.dir / "hi.yft.xml").iterfind("Drawable/DrawableModelsHigh/Item/Geometries/Item"):
            at = [tuple(round(float(x), 3) for x in row.split()[:3]) for row in g.findtext("VertexBuffer/Data").strip().splitlines()]
            index = [at[int(i)] for i in g.findtext("IndexBuffer/Data").split()]
            for i in range(0, len(index), 3):
                edges.update(frozenset(e) for e in ((index[i], index[i + 1]), (index[i + 1], index[i + 2]), (index[i], index[i + 2])) if e[0] != e[1])
        self.assertGreater(len(edges), 2000)
        self.assertEqual(sum(n == 1 for n in edges.values()), 0, "open edges")

    def test_what_lies_inside_gives_way_before_the_paint(self):
        lines, n = ["mtllib car.mtl"], 0
        for row in (("Body", "carpaint", (0, 0, 0.75), (0.9, 2.2, 0.5), 90), ("Interior", "interior", (0, 0, 0.75), (0.6, 1.2, 0.25), 90),
                    *((f"Wheel_{k}", "tire", (x, y, 0.33), (0.1, 0.33, 0.33), 12) for k, x, y in
                      (("FL", -0.95, 1.4), ("FR", 0.95, 1.4), ("RL", -0.95, -1.4), ("RR", 0.95, -1.4)))):
            more, count = ball(*row, n)
            lines, n = lines + more, n + count
        (self.dir / "car.obj").write_text("\n".join(lines) + "\n", "utf-8")
        (self.dir / "car.mtl").write_text("newmtl carpaint\nKd 0.7 0.1 0.1\nnewmtl interior\nKd 0.2 0.2 0.2\nnewmtl tire\nKd 0 0 0\n", "utf-8")
        d = run("vehicle", "new", "abc_ball", self.dir / "car.obj", "--like", "sultan", "--triangles", 21000, "--out", self.dir / "resources", code=0)
        thin = d["model"]["thinned"]
        self.assertEqual(next(iter(thin["fewer_triangles"])), "Interior", "the answer says who paid for the limit")
        self.assertGreater(thin["kept_outside"], 0.95)
        self.assertLess(thin["kept_inside_and_below"], 0.5)
        enough = thin["nothing_lost_with"].split()
        run("vehicle", "new", "abc_few", self.dir / "car.obj", "--like", "sultan", "--triangles", 6000, "--out", self.dir / "resources", code=0)
        whole = run("vehicle", "new", "abc_whole", self.dir / "car.obj", "--like", "sultan", *enough, "--out", self.dir / "resources", code=0)
        self.assertNotIn("thinned", whole["model"])
        few = model.read(self.dir / "resources/abc_few/stream/abc_few_hi.yft")
        self.assertGreater(sum(s["triangles"] for s in few.shaders if "paint" in s["name"]), 4000, "also with little to spend")
        hi = model.read(self.dir / "resources/abc_ball/stream/abc_ball_hi.yft")
        paint = sum(s["triangles"] for s in hi.shaders if "paint" in s["name"])
        every = hi.lods["high"]["triangles"]
        self.assertGreater(paint, 15500, "the paint has 16,000 and keeps nearly all of them")
        self.assertLess(every, 21000 * 1.05 + 4 * 300)


if __name__ == "__main__":
    unittest.main()

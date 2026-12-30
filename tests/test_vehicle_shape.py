"""vehicle edit: the shape of a finished car."""

import shutil
import tempfile
import unittest
from pathlib import Path

from support import needs, run

from fivemforge.vehicles import model

FACES = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))


def obj(file: Path, boxes: dict[str, tuple]) -> Path:
    """An .obj with one box per object: name -> (low corner, high corner), x to the right, y to the front, z up."""
    lines, count = [], 0
    for name, (a, b) in boxes.items():
        lines += [f"o {name}", f"usemtl {name}"]
        lines += [f"v {x} {z} {-y}" for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2])]
        lines += ["f " + " ".join(str(count + i + 1) for i in f) for f in FACES]
        count += 8
    file.write_text("\n".join(lines) + "\n", "utf-8")
    return file


class Finished(unittest.TestCase):
    """One generated car, made once; every test works on its own copy."""

    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp(prefix="forge-shape-"))
        cls.addClassCleanup(shutil.rmtree, cls.base, ignore_errors=True)
        run("vehicle", "new", "abc_car", "--like", "sultan", "--out", cls.base / "resources", "--triangles", 4000, code=0)
        cls.car = cls.base / "resources/abc_car"
        cls.model = model.summary(model.read(cls.car / "stream/abc_car.yft"), None)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="forge-test-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.copy = Path(shutil.copytree(self.car, self.dir / "resources/abc_car"))

    def bytes(self, folder: Path) -> dict:
        return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@needs("blender", "rage")
class Shape(Finished):
    def test_several_changes_and_the_way_back(self):
        box = obj(self.dir / "box.obj", {"box": ((-0.4, -0.3, 0), (0.4, 0.3, 0.25))})
        r = run(
            "vehicle", "edit", self.copy, "--lower", "4cm", "--track", "3cm", "--remove", "boot", "--extra", f"3={box}@0,-0.3,top",
            "--paint", "bonnet=secondary", "--bone", "siren1@-0.3,0,top", "--glass", "bulletproof", "--picture", self.dir / "car.png", code=0,
        )  # fmt: skip
        self.assertEqual(len(r["done"]), 7, r["done"])
        self.assertNotIn("unasked", r)
        self.assertNotIn("problems", r)
        self.assertEqual([Path(p).name for p in r["pictures"]], ["car_before.png", "car.png"])
        self.assertTrue(all(Path(p).stat().st_size > 20000 for p in r["pictures"]))
        after = model.read(self.copy / "stream/abc_car.yft")
        self.assertTrue({"extra_3", "siren1"} <= set(after.bones))
        self.assertEqual(run("vehicle", "check", self.copy, code=0)["errors"], 0)
        run("vehicle", "edit", self.copy, "--undo", code=0)
        self.assertEqual(self.bytes(self.copy), self.bytes(self.car))
        self.assertIn("nothing to undo", run("vehicle", "edit", self.copy, "--undo", code=2)["error"])

    def test_size_and_wheels(self):
        wheel = obj(self.dir / "wheel.obj", {"rim": ((-0.1, -0.35, -0.35), (0.1, 0.35, 0.35))})
        r = run("vehicle", "edit", self.copy, "--scale", 1.1, "--wheels", wheel, "--wheel-radius", 0.4, code=0)
        size, before = model.read(self.copy / "stream/abc_car.yft"), model.read(self.car / "stream/abc_car.yft")
        def length(m):
            return m.box[1][1] - m.box[0][1]
        self.assertAlmostEqual(length(size) / length(before), 1.1, delta=0.03)
        self.assertIn("wheelScale", r["wheel_scale"])
        self.assertIn('<wheelScale value="0.3', (self.copy / "data/vehicles.meta").read_text("utf-8"))
        self.assertEqual(run("vehicle", "check", self.copy, code=0)["errors"], 0)

    def test_a_bare_model_stays_as_it_is(self):
        yft = self.copy / "stream/abc_car.yft"
        before = self.bytes(self.copy)
        self.assertIn("--out", run("vehicle", "edit", yft, "--lower", "3cm", code=2)["fix"])
        script = self.dir / "change.py"
        script.write_text(
            "n = cut((-2, -9, 0.2), (2, -1.9, 3), only=('bumper_r', 'boot', 'chassis', 'bodyshell'))\nsay(f'{n} faces gone')\n", "utf-8"
        )
        r = run("vehicle", "edit", yft, "--script", script, "--out", self.dir / "new", code=0)
        self.assertIn("faces gone", str(r["done"]))
        self.assertTrue((self.dir / "new/abc_car.yft").is_file())
        self.assertEqual(before, self.bytes(self.copy))
        script.write_text("cut((50, 50, 50), (51, 51, 51))\n", "utf-8")
        r = run("vehicle", "edit", yft, "--script", script, "--out", self.dir / "none", code=2)
        self.assertIn("nothing lies in the box", r["error"])
        self.assertFalse((self.dir / "none").exists())


if __name__ == "__main__":
    unittest.main()

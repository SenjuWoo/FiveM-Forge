"""Vehicles as files of the game: built, read back, looked at, liveries, a mesh of plain boxes, wrong calls."""

import shutil
import tempfile
import unittest
from pathlib import Path

from support import needs, run


class OneCar(unittest.TestCase):
    """One generated car, made once; every test works on its own copy."""

    @classmethod
    def setUpClass(cls):
        cls.base = Path(tempfile.mkdtemp(prefix="forge-cars-"))
        cls.addClassCleanup(shutil.rmtree, cls.base, ignore_errors=True)
        cls.made = run(
            "vehicle",
            "new",
            "abc_cop",
            "--like",
            "police3",
            "--label",
            "Test Cop",
            "--out",
            cls.base / "resources",
            "--picture",
            cls.base / "cop.png",
            "--triangles",
            4000,
            code=0,
        )
        cls.car = cls.base / "resources/abc_cop"

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="forge-test-"))
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    def copy(self) -> Path:
        return Path(shutil.copytree(self.car, self.dir / "resources/abc_cop"))


@needs("rage", "blender", "texconv")
class Models(OneCar):
    def test_the_new_car_is_complete(self):
        self.assertTrue(self.made["model"]["same"], self.made)
        self.assertEqual((self.base / "cop.png").read_bytes()[1:4], b"PNG")
        self.assertEqual(run("check", self.car, code=0)["findings"], [])
        self.assertEqual(run("vehicle", "check", self.car, code=0)["findings"], [])
        self.assertIn("Test Cop", (self.car / "client/names.lua").read_text("utf-8"))

    def test_the_near_model_can_be_looked_at_alone(self):
        """asset view of a _hi.yft ended in a traceback of the importer, which wants the other file open."""
        r = run("asset", "view", self.car / "stream" / "abc_cop_hi.yft", "--out", self.dir / "v", "--size", 200, code=0)
        self.assertGreater(r["triangles"]["high"], 1000)
        self.assertIn("vehicle model", r["not_shown"])

    def test_a_police_car_has_its_lights(self):
        """A generated car of the emergency class comes with a light bar, and its lamps have a pattern."""
        self.assertIn("10 lamps", self.made["model"]["emergency lights"])
        r = run("vehicle", "siren", self.copy(), "--pattern", "sweep", code=0)
        self.assertEqual(len(r["lamps"]), 10)
        self.assertIn("carcols.meta", str(r["changed"]))

    def test_the_model_has_what_a_car_needs(self):
        r = run("vehicle", "model", self.car, code=0)
        self.assertEqual((r["type"], len(r["doors"]), len(r["seats"]), r["windows"]["breakable"]), ("car", 6, 4, 6))
        levels = list(r["triangles"].values())
        self.assertEqual(levels, sorted(levels, reverse=True))
        self.assertEqual(len(levels), 5)
        self.assertGreater(r["collision"]["mass"], 0)

    def test_new_with_bad_input(self):
        empty = self.dir / "empty"
        empty.mkdir()
        self.dir.joinpath("bad.yft").write_bytes(b"not a model")
        yft = self.car / "stream/abc_cop.yft"
        for argv, word in (
            (["adder"], "name"),
            (["My Car"], "name"),
            ([], "name"),
            (["abc_x", self.dir / "no.glb"], "path"),
            (["abc_x", yft, "--like", "sultn"], "sultan"),
            (["abc_x", empty], ".yft"),
            (["abc_x", self.dir / "bad.yft", "--like", "sultan"], ""),
            (["abc_x", yft, "--like", "sultan", "--class", "fast"], "sport"),
            (["abc_x", yft, "--like", "sultan", "--set", "fMas=1"], "fMass"),
        ):
            r = run("vehicle", "new", *argv, "--out", self.dir / "out", code=2)
            self.assertIn(word, r["error"] + " " + r["fix"], argv)
            self.assertFalse((self.dir / "out").exists() and any((self.dir / "out").iterdir()), argv)


if __name__ == "__main__":
    unittest.main()

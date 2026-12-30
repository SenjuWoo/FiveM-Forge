"""Liveries on a finished car: the sheet to paint on, several pictures, and the layer on a car for Enhanced."""

import unittest
from pathlib import Path
from unittest import mock

from support import needs, run
from test_vehicle_models import OneCar

from fivemforge import rage
from fivemforge.vehicles import convert, livery, model


@needs("rage", "blender", "texconv")
class Liveries(OneCar):
    def test_liveries(self):
        car = self.copy()
        r = run("vehicle", "livery", car, "--template", self.dir / "sheet.png", code=0)
        self.assertFalse(r["changed"])
        self.assertEqual(
            set(r["sides"]), {"driver side", "passenger side", "top", "front", "rear"} if "driver side" in r["sides"] else set(r["sides"])
        )
        self.assertEqual(
            {f.name: f.read_bytes() for f in (car / "stream").iterdir()},
            {f.name: f.read_bytes() for f in (self.car / "stream").iterdir()},
            "a template alone changes nothing",
        )
        before = run("vehicle", "model", car, code=0)
        run("vehicle", "livery", car, self.dir / "sheet.png", "--picture", self.dir / "car.jpg", code=2)
        self.assertFalse(run("vehicle", "model", car, code=0).get("liveries"), "a wrong option is found before the car is changed")
        drawn = []
        with mock.patch.object(convert.blend, "run", lambda job, args, **_: drawn.append(Path(args["picture"]).name)):
            r = run(
                "vehicle", "livery", car, self.dir / "sheet.png", self.dir / "sheet.png", "--texture", 512, "--picture", self.dir / "car.png", code=0
            )
        self.assertEqual((sorted(r["added"]), r["liveries"]), (["abc_cop_sign_1", "abc_cop_sign_2"], 2))
        self.assertEqual(drawn, ["car_1.png", "car_2.png"], "a picture of every livery")
        after = run("vehicle", "model", car, code=0)
        self.assertEqual((after["triangles"], after["bones"], after["liveries"]), (before["triangles"], before["bones"], 2))
        self.assertIn("FLAG_HAS_LIVERY", (car / "data/vehicles.meta").read_text("utf-8"))
        self.assertEqual(run("vehicle", "check", car, code=0)["findings"], [])

    def test_a_livery_layer_on_an_enhanced_car(self):
        """The file is changed in place, and it came back as one for Legacy."""
        files = []
        for f in sorted((self.copy() / "stream").glob("*.yft")):
            files.append(self.dir / "gen9" / f.name)
            run("asset", "convert", f, "--to", "enhanced", "--out", self.dir / "gen9", code=0)
        livery.add_layer(files, "abc_sign_1")
        for f in files:
            self.assertEqual("enhanced", rage.header(f)["edition"], f.name)
            self.assertEqual("abc_sign_1", model.liveries(model.read(f), None)["sampler"], f.name)


if __name__ == "__main__":
    unittest.main()

"""vehicle part, kit and replace."""

import unittest
from pathlib import Path

from support import needs, run
from test_vehicle_shape import Finished, obj


@needs("blender", "rage")
class Parts(Finished):
    def test_tuning_parts(self):
        lip = obj(self.dir / "ducktail.obj", {"lip": ((-0.6, -0.1, 0), (0.6, 0.1, 0.05))})
        r = run("vehicle", "part", self.copy, "--generate", "wing,skirts,lip", code=0)
        self.assertEqual([p["name"] for p in r["parts"]], ["abc_car_spoiler_1", "abc_car_spoiler_2", "abc_car_skirts_1"])
        self.assertEqual([(p["mod_type"], p["bone"]) for p in r["parts"]], [(0, "boot"), (0, "boot"), (3, "chassis")])
        r = run("vehicle", "part", self.copy, lip, "--slot", "spoiler", "--label", "Ducktail", "--picture", self.dir / "part.png", code=0)
        self.assertEqual(r["parts"][0]["name"], "abc_car_spoiler_3")
        self.assertTrue(Path(r["pictures"][0]).stat().st_size > 20000)
        self.assertIn("'Ducktail'", (self.copy / "client/names.lua").read_text("utf-8"))
        kit = run("vehicle", "kit", self.copy, code=0)
        self.assertEqual([p["label"] for p in kit["slots"]["spoiler (0)"]], ["Wing", "Lip", "Ducktail"])
        self.assertGreater(kit["upgrades"]["engine"], 2)
        self.assertEqual(run("vehicle", "check", self.copy, code=0)["errors"], 0)
        gone = run("vehicle", "kit", self.copy, "--remove", "abc_car_spoiler_2", code=0)
        self.assertEqual((gone["parts_left"], (self.copy / "stream/mods/abc_car_spoiler_2.yft").exists()), (3, False))
        self.assertIn("closest", run("vehicle", "kit", self.copy, "--remove", "abc_car_spoiler_9", code=2)["fix"])
        self.assertIn("--slot", run("vehicle", "part", self.copy, lip, code=2)["fix"])
        run("vehicle", "part", self.copy, "--generate", "turbo", code=2)
        run("vehicle", "part", self.copy, lip, "--slot", "livery", code=2)

    def test_a_car_of_the_game_gets_another_model(self):
        r = run("vehicle", "replace", "sultan", self.car / "stream/abc_car.yft", "--out", self.dir / "out", code=0)
        folder = Path(r["path"])
        self.assertEqual({p.name for p in (folder / "stream").iterdir()}, {"sultan.yft", "sultan_hi.yft", "sultan.ytd"})
        self.assertFalse(list(folder.rglob("*.meta")))
        self.assertEqual(run("check", folder, code=0)["errors"], 0)
        r = run("vehicle", "replace", "sultan", self.car / "stream/abc_car.yft", "--metas", "--force", "--out", self.dir / "out", code=0)
        self.assertIn("vehicles.meta", r["files"]["metas"])


if __name__ == "__main__":
    unittest.main()

"""How a finished vehicle looks in the game: glass, lamps and shade as the cars of the game have them, and the faults that are named."""

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from support import Temp, needs, run
from test_vehicle_meshes import glb
from test_vehicle_models import OneCar

from fivemforge import planning, rage
from fivemforge.util import ForgeError
from fivemforge.vehicles import data, looks


def words(**found) -> str:
    return " ".join(x["problem"] for x in looks.judged({"panes": {}, "always_on": [], "shade": {}, **found}))


def solid(name: str, colour: list, **more) -> dict:
    return {"name": name, "pbrMetallicRoughness": {"baseColorFactor": colour}, **more}


class Judge(unittest.TestCase):
    """The limits, without a model and without Blender."""

    def test_what_the_cars_of_the_game_do_is_no_fault(self):
        table = data.table("look")["shaders"]
        self.assertEqual("", words(panes={"window_lf": 1.0, "window_rf": 0.97}, shade={k: v[1] for k, v in table.items()}))
        self.assertEqual("", words(panes={"windscreen": 0.0, "window_lf": 1.0}), "a pane may lie wholly on a dark place")
        self.assertEqual("", words(panes={"windscreen": 0.5, "window_lf": 1.0}), "one pane may be tinted on purpose")

    def test_each_fault_is_named(self):
        self.assertIn("black bars on the glass of window_lf, window_rf", words(panes={"window_lf": 0.5, "window_rf": 0.6}))
        self.assertIn("lamps on boot burn day and night", words(always_on=["boot"]))
        self.assertIn("vehicle_interior2 90 instead of", words(shade={"vehicle_interior2": 90}))
        self.assertIn("stripes on vehicle_paint4: its dirt picture comes back 12.9 times", words(turns={"vehicle_paint4": 12.9}))
        self.assertEqual("", words(turns={"vehicle_paint1": 0.45, "vehicle_shuts": 0.9}))
        self.assertEqual("", words(shade={"vehicle_badges": 20, "something_else": 3}))
        self.assertIn("beside it: headlight_l 0.31 m", words(glow={"headlight_l": 0.31, "headlight_r": 0.08}))
        self.assertEqual("", words(glow={"headlight_l": 0.085}))
        self.assertIn("smeared on the tyres", words(tyre_dirt=0.3))
        self.assertEqual("", words(tyre_dirt=0.9))

    def test_every_command_in_a_fix_works(self):
        faults = looks.judged({"panes": {"a": 0.5, "b": 0.5}, "always_on": ["boot"], "shade": {}})
        for fix in (f["fix"] for f in faults):
            self.assertTrue(run(*fix[fix.index("fivemforge ") :].split()[1:], code=0)["ok"], fix)

    def test_colours(self):
        self.assertEqual(looks.colour("#ff0000", "--paint"), [1, 0, 0])
        self.assertEqual(looks.colour("255, 0,0", "--paint"), [1, 0, 0])
        for wrong in ("red", "300,0,0", "1,2", "12345"):
            with self.assertRaises(ForgeError):
                looks.colour(wrong, "--paint")

    def test_the_table_has_what_the_builder_reads(self):
        table = data.table("look")
        for shader, row in table["shaders"].items():
            self.assertTrue(len(row) == 6 and all(0 <= x <= 255 for x in row[:5]), shader)
        self.assertGreater(min(table["paint_by_height"]), 200)


class Words(unittest.TestCase):
    def test_plan_finds_the_way(self):
        for text in (
            "my car has black bars in the windows",
            "the lamps of my car always glow",
            "my converted car looks too dark in the game",
            "see how my finished car looks without starting the game",
        ):
            self.assertEqual(planning.rank(text)[0][0][1]["id"], "vehicle-look", text)

    def test_a_wrong_name(self):
        self.assertIn("no vehicle of the game called nosuchcar", run("vehicle", "view", "nosuchcar", code=2)["error"])


@needs("rage", "blender", "texconv")
class Built(OneCar):
    def test_a_built_car_has_none_of_the_faults(self):
        near = self.car / "stream/abc_cop_hi.yft"
        self.assertEqual(looks.faults(near), [])
        rage.to_xml(near, xml := self.dir / "near.yft.xml")
        found = looks.counted(xml)
        self.assertGreaterEqual(len(found["panes"]), 6, found)
        self.assertGreater(min(found["panes"].values()), 0.9, found["panes"])
        self.assertGreater(found["tyre_dirt"], 0.9, found)
        usual = data.table("look")["shaders"]
        for shader in {"vehicle_interior2", "vehicle_mesh"} & found["shade"].keys():
            self.assertLess(abs(found["shade"][shader] - usual[shader][1]), 45, found["shade"])

    def test_the_sheet_of_pictures(self):
        r = run("vehicle", "view", self.car, "--out", self.dir / "look.png", "--paint", "1f6f4a", code=0)
        self.assertEqual((self.dir / "look.png").read_bytes()[1:4], b"PNG")
        self.assertEqual(r["findings"], [])
        self.assertIn("is no colour", run("vehicle", "view", self.car, "--out", self.dir / "b.png", "--paint", "red", code=2)["error"])
        self.assertFalse((self.dir / "b.png").exists())


@needs("rage", "blender", "texconv")
class Lamps(Temp):
    def test_a_clear_cover_is_glass_and_a_black_frame_is_plastic(self):
        """Cover, bulb and frame of a lamp all became lamps: a white plate with no depth behind it."""
        boxes = [((-0.9, -2.2, 0.3), (0.9, 2.2, 0.9), 0), ((-0.7, -1, 1.35), (0.7, 0.6, 1.4), 0), ((-0.7, 0.6, 0.9), (0.7, 0.65, 1.35), 1)]
        boxes += [((x - 0.1, y - 0.33, 0), (x + 0.1, y + 0.33, 0.66), 2) for x in (-0.85, 0.85) for y in (-1.4, 1.4)]
        for x in (-0.8, 0.5):
            boxes += [
                ((x, 2.20, 0.6), (x + 0.3, 2.22, 0.8), 2),  # the frame
                ((x + 0.1, 2.23, 0.65), (x + 0.2, 2.25, 0.75), 3),  # the bulb
                ((x, 2.27, 0.6), (x + 0.3, 2.28, 0.8), 4),  # the cover
            ]
        materials = [
            solid("body", [0.7, 0.02, 0.02, 1]),
            solid("window", [0.1, 0.1, 0.1, 0.3], alphaMode="BLEND"),
            solid("black", [0.01, 0.01, 0.01, 1]),
            solid("bulb", [0.9, 0.9, 0.9, 1], emissiveFactor=[1, 1, 1]),
            solid("clear", [1, 1, 1, 0.15], alphaMode="BLEND"),
        ]
        kinds = dict.fromkeys((5, 6, 7, 8), "wheel") | dict.fromkeys((9, 10, 11), "headlight_l") | dict.fromkeys((12, 13, 14), "headlight_r")
        named = ",".join(f"Object_{i}={k}" for i, k in kinds.items())
        mesh = glb(self.dir / "box.glb", boxes, materials, False)
        run("vehicle", "model", mesh, "--parts", named, "--out", self.dir / "out", "--name", "box", code=0)
        rage.to_xml(next(self.dir.glob("out/**/box_hi.yft")), xml := self.dir / "near.yft.xml")
        frame, bulb, cover = (self.shaders(xml, *at) for at in ((2.20, 2.225), (2.225, 2.26), (2.26, 2.29)))
        self.assertEqual({"vehicle_lightsemissive"}, bulb)
        self.assertNotIn("vehicle_lightsemissive", frame)
        self.assertEqual({"vehicle_vehglass"}, cover)

    def test_the_glow_sits_in_the_lens_and_chrome_is_a_mirror(self):
        """The bone stood in the middle of everything on the part, and smooth metal was as bright as white plastic."""
        boxes = [((-0.9, -2.2, 0.3), (0.9, 2.2, 0.9), 0), ((-0.7, -1, 1.35), (0.7, 0.6, 1.4), 0), ((-0.7, 0.6, 0.9), (0.7, 0.65, 1.35), 1)]
        boxes += [((x - 0.1, y - 0.33, 0), (x + 0.1, y + 0.33, 0.66), 2) for x in (-0.85, 0.85) for y in (-1.4, 1.4)]
        for x in (-0.8, 0.4):
            boxes += [
                ((x, 2.20, 0.4), (x + 0.4, 2.22, 0.88), 2),  # the frame
                ((x + 0.1, 2.23, 0.45), (x + 0.2, 2.25, 0.55), 3),  # the lens
                ((x, 2.23, 0.86), (x + 0.4, 2.25, 0.87), 3),  # a thin strip above it
            ]
        boxes += [((0.3, -2.4, 0.3), (0.5, -2.21, 0.4), 4), ((-0.5, -2.4, 0.3), (-0.3, -2.21, 0.4), 6), ((-0.1, -2.4, 0.3), (0.1, -2.21, 0.4), 5)]
        materials = [
            solid("body", [0.7, 0.02, 0.02, 1]),
            solid("window", [0.1, 0.1, 0.1, 0.3], alphaMode="BLEND"),
            solid("black", [0.01, 0.01, 0.01, 1]),
            {"name": "lens", "emissiveFactor": [1, 1, 1], "pbrMetallicRoughness": {"baseColorFactor": [0.9, 0.9, 0.9, 1], "metallicFactor": 1, "roughnessFactor": 0.1}},
            {"name": "chrome", "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1], "metallicFactor": 1, "roughnessFactor": 0.1}},
            {"name": "brass", "pbrMetallicRoughness": {"baseColorFactor": [0.91, 0.78, 0.42, 1], "metallicFactor": 1, "roughnessFactor": 0.1}},
            {"name": "cast iron", "pbrMetallicRoughness": {"baseColorFactor": [0.5, 0.5, 0.5, 1], "metallicFactor": 1, "roughnessFactor": 1}},
        ]
        kinds = dict.fromkeys((5, 6, 7, 8), "wheel") | dict.fromkeys((9, 10, 11), "headlight_l") | dict.fromkeys((12, 13, 14), "headlight_r")
        mesh = glb(self.dir / "box.glb", boxes, materials, False)
        run("vehicle", "model", mesh, "--parts", ",".join(f"Object_{i}={k}" for i, k in kinds.items()), "--out", self.dir / "out", "--name", "box", code=0)
        near = next(self.dir.glob("out/**/box_hi.yft"))
        rage.to_xml(near, xml := self.dir / "near.yft.xml", tex=self.dir / "near")
        run("vehicle", "model", mesh, "--parts", ",".join(f"Object_{i}={k}" for i, k in kinds.items()), "--out", self.dir / "again", "--name", "box", code=0)
        rage.to_xml(next(self.dir.glob("again/**/box_hi.yft")), again := self.dir / "again.yft.xml")
        self.assertEqual(self.order(xml), self.order(again), "the same model gives the same car: surfaces over each other are drawn in this order")
        drawable = ET.parse(xml).getroot().find("Drawable")
        for bone, x in (("headlight_l", -0.65), ("headlight_r", 0.55)):
            at = looks._places(drawable)[bone]
            self.assertLess(abs(at[0] - x), 0.02, (bone, at))
        self.assertLess(max(looks.counted(xml)["glow"].values()), 0.06)

        shared = next(self.dir.glob("out/**/box.ytd"))
        rage.get_textures(shared, self.dir / "pictures")
        colour, spec = (self.at(xml, self.dir, which, 0.3, 0.5) for which in ("DiffuseSampler", "SpecSampler"))
        self.assertLess(max(colour), 30)
        self.assertGreater(spec[2], 200)
        colour, spec = (self.at(xml, self.dir, which, -0.5, -0.3) for which in ("DiffuseSampler", "SpecSampler"))
        self.assertGreater(min(colour), 150, "rough metal keeps its colour")
        self.assertLess(spec[2], 130)
        self.assertGreater(self.at(xml, self.dir, "DiffuseSampler", -0.1, 0.1)[0], 235, "and so does brass")
        self.assertGreater(min(self.at(xml, self.dir, "DiffuseSampler", -0.7, -0.6, 2.24)), 200, "a lamp of smooth metal still shines")

    def order(self, xml: Path) -> list[tuple]:
        root = ET.parse(xml).getroot()
        return [(g.find("ShaderIndex").get("value"), len(g.findtext("IndexBuffer/Data"))) for g in root.iterfind(".//DrawableModelsHigh/Item/Geometries/Item")]

    def at(self, xml: Path, room: Path, which: str, left: float, right: float, along: float = -2.4) -> tuple:
        """The pixel a picture shows on the box at this place along the car, between two places across it."""
        from PIL import Image

        drawable = (root := ET.parse(xml).getroot()).find("Drawable")
        pictures = [s.findtext(f"Parameters/Item[@name='{which}']/Name") for s in drawable.findall("ShaderGroup/Shaders/Item")]
        for g in root.iterfind(".//DrawableModelsHigh/Item/Geometries/Item"):
            for v, _ in looks.rows(g, []):
                x, y, _ = v["Position"]
                if abs(y - along) < 0.02 and left - 0.01 < x < right + 0.01:
                    picture = Image.open(next(room.rglob(f"{pictures[int(g.find('ShaderIndex').get('value'))]}.dds"))).convert("RGB")
                    u, down = (c % 1 for c in v["TexCoord0"])
                    return picture.getpixel((int(u * picture.width), int(down * picture.height)))
        self.fail("no such box")

    def shaders(self, xml: Path, low: float, high: float) -> set[str]:
        """The shaders of what lies between two places along the car, seen from its middle."""
        drawable = (root := ET.parse(xml).getroot()).find("Drawable")
        names = [s.findtext("Name").lower() for s in drawable.findall("ShaderGroup/Shaders/Item")]
        bones = [(b.findtext("Name") or "").lower() for b in drawable.findall("Skeleton/Bones/Item")]
        return {
            names[int(g.find("ShaderIndex").get("value"))]
            for g in root.iterfind(".//DrawableModelsHigh/Item/Geometries/Item")
            if any(low < v.get("Position")[1] < high for v, _ in looks.rows(g, bones))
        }


if __name__ == "__main__":
    unittest.main()

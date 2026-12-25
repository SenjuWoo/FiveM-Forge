"""Which way green points in a normal map: up in a model file, down in the game. Every importer asks the same question."""
import unittest

from support import Temp, needs, run
from test_weapons import GUN, glb

from fivemforge.assets import images
from fivemforge.clothing import images as pixels
from fivemforge.clothing import model

UP = (110, 200, 220)  # leans up: a vector of length one with much green
DOWN = 255 - UP[1]
CAR = {"Body": [((-1, 0.3, -2.2), (1, 1.2, 2.2))],
       **{f"Wheel_{n}": [((x - 0.1, 0, z - 0.33), (x + 0.1, 0.66, z + 0.33))] for n, x, z in (("FL", 0.9, 1.4), ("FR", -0.9, 1.4), ("RL", 0.9, -1.4), ("RR", -0.9, -1.4))}}


def green(path) -> int:
    channel = pixels.load(path).channel(1)
    return sum(channel) // len(channel)


class Garment(Temp):
    @needs("texconv")
    def test_a_garment(self):
        source = pixels.blank(16, 16, (*UP, 255)).save(self.dir / "bump.png")
        cloth = {"colour": [0.5] * 3, "alpha": 1.0, "image": "", "normal": str(source), "rough": ""}
        for directx, want in ((False, DOWN), (True, UP[1])):
            with self.subTest(directx=directx):
                (self.dir / str(directx)).mkdir()
                self.assertEqual(green(model.paint([cloth], self.dir / str(directx), 16, directx)[1]), want)


@needs("texconv", "rage")
class Pictures(Temp):
    def test_loose_pictures_are_taken_as_they_are(self):
        art = self.dir / "art"
        art.mkdir()
        wave = pixels.blank(64, 64)
        for i in range(64 * 64):
            wave.data[i * 4: i * 4 + 4] = bytes((128, *((200, 232) if i // 64 % 2 else (90, 246)), 255))
        wave.save(art / "wall_n.png")
        pixels.blank(64, 64, (90, 200, 40, 255)).save(art / "wall.png")
        self.assertTrue(images.is_normal_map(images.load(art / "wall_n.png")))
        rows = run("texture", "make", art, "--out", self.dir / "a", "--no-mips", code=0)["textures"]
        self.assertIn("--opengl when it points up", str(rows))
        rows = run("texture", "make", art, "--out", self.dir / "b", "--no-mips", "--opengl", code=0)["textures"]
        self.assertIn("green turned down", str(rows))
        first, turned = (images.load(self.dir / d / "wall_n.dds").data[64 * 4 + 1] for d in "ab")
        self.assertAlmostEqual(first, 200, delta=6)
        self.assertAlmostEqual(turned, 55, delta=6)
        self.assertAlmostEqual(green(self.dir / "b/wall.dds"), 200, delta=6)  # a picture that is no normal map stays
        self.assertIn("none of these", run("texture", "make", art / "wall.png", "--out", self.dir / "c", "--opengl", code=2)["error"])


@needs("rage", "texconv", "blender")
class Meshes(Temp):
    def both(self, make, file, texture):
        """make(folder, extra words) writes a resource or folder; the green of its normal map without and with --directx."""
        for words, want in (([], DOWN), (["--directx"], UP[1])):
            with self.subTest(words=words):
                out = self.dir / f"out{len(words)}"
                make(out, words)
                run("texture", "extract", next(out.rglob(file)), texture, "--png", "--out", out / "png", code=0)
                self.assertAlmostEqual(green(out / "png" / f"{texture}.png"), want, delta=6)

    def test_a_prop(self):
        src = glb(self.dir / "crate.glb", {"crate": [((-0.5, 0, -0.5), (0.5, 1, 0.5))]}, bump=UP)
        self.both(lambda out, words: run("map", "prop", src, "--name", "abc_crate", "--edition", "legacy", "--out", out, *words, code=0), "abc_crate.ydr", "abc_crate_m0_n")

    def test_a_weapon(self):
        src = glb(self.dir / "gun.glb", GUN, bump=UP)
        self.both(lambda out, words: run("weapon", "new", "WEAPON_VIPER", "--like", "WEAPON_PISTOL", "--model", src, "--out", out, *words, code=0), "w_pi_viper.ytd", "w_pi_viper_n")

    def test_a_vehicle(self):
        src = glb(self.dir / "car.glb", CAR, bump=UP)
        self.both(lambda out, words: run("vehicle", "model", src, "--name", "abc_box", "--out", out, *words, code=0), "abc_box.ytd", "abc_box_bump_n")


if __name__ == "__main__":
    unittest.main()

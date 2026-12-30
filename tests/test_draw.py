"""draw: words into signs. The pixels are measured; how good it looks was judged on the pictures."""
import unittest

from support import Temp, needs, run

from fivemforge.assets import letters, paint
from fivemforge.clothing.images import blank
from fivemforge.util import ForgeError


def fonts():
    try:
        return bool(letters.find(letters.FALLBACK, "Ab"))
    except ForgeError:  # a machine without any font
        return False


class Shapes(unittest.TestCase):
    def test_a_box_covers_its_pixels_and_halves(self):
        m = paint.mask(paint.box(1, 1, 3.5, 3), 6, 4)
        self.assertEqual([m[6 + i] for i in range(6)], [0, 255, 255, 128, 0, 0])
        self.assertEqual(sum(m[:6]), 0)

    def test_a_hole_stays_open(self):
        m = paint.mask(paint.ring(paint.box(0, 0, 9, 9), paint.box(3, 3, 6, 6)), 9, 9)
        self.assertEqual((m[4 * 9 + 4], m[0]), (0, 255))

    def test_colour_on_clear_ground_has_no_dark_rim(self):
        img = blank(1, 1)
        paint.lay(img, bytes([128]), (200, 100, 50))
        self.assertEqual(list(img.data), [200, 100, 50, 128])

    def test_wear_makes_nothing_visible(self):
        self.assertEqual(max(paint.wear(blank(64, 64), 0.9).data[3::4]), 0)

    def test_camouflage_has_no_seam_and_every_colour(self):
        img = paint.camo((128, 128), ["#ff0000", "#00ff00", "#0000ff", "#ffffff"])
        pixels = [bytes(img.data[i : i + 3]) for i in range(0, len(img.data), 4)]
        self.assertEqual(len(set(pixels)), 4)
        self.assertGreater(min(pixels.count(c) for c in set(pixels)) / 128**2, 0.05)
        self.assertLess(sum(pixels[y * 128] != pixels[y * 128 + 127] for y in range(128)), 25)


@unittest.skipUnless(fonts(), "needs a TrueType font on this PC")
class Words(Temp):
    def test_every_style_has_letters_and_stays_inside(self):
        for style in paint.STYLES:
            with self.subTest(style=style):
                img, _ = paint.sign("Ab Cd", "ef", style, (256, 128))
                self.assertGreater(len({bytes(img.data[i : i + 4]) for i in range(0, len(img.data), 4)}), 3)
                if style in paint.CLEAR:
                    self.assertEqual(img.data[3], 0)

    def test_umlauts(self):
        font = letters.find(letters.FALLBACK, "ÄÖÜßñé")
        self.assertGreater(len(font.line("Ä")[0]), len(font.line("A")[0]))

    def test_input(self):
        own, new = self.write("mine.png", "mine"), str(self.dir / "a.png")
        for more, said in (
            (["sign", "--out", new], "words"),
            (["sign", "A"], "--out"),
            (["sign", "A", "--out", str(self.dir / "a.jpg")], ".png"),
            (["sign", "A", "--out", str(own)], "exists"),
            (["sign", "A", "--size", "9x9", "--out", new], "pixels"),
            (["sign", "A", "--size", "big", "--out", new], "1024x512"),
            (["sign", "A", "--font", "nosuchfont", "--out", new], "on this PC"),
            (["sign", "A", "--colours", "bluish", "--out", new], "bluish"),
            (["camo", "--colours", "#ffffff", "--out", new], "two to six"),
            (["wear", "--out", new], "picture"),
            (["sign", "A", "--wear", "3", "--out", new], "0 to 1"),
        ):
            with self.subTest(more=more):
                got = run("draw", *more, code=2)
                self.assertIn(said, got["error"] + got["fix"])
        self.assertEqual(own.read_text(), "mine")

    @needs("blender", "rage")
    def test_a_sign_becomes_a_prop(self):
        got = run("draw", "sign", "Bäckerei", "--size", "256x128", "--prop", str(self.dir / "abc_sign"), "--wide", "1.5")
        self.assertEqual([round(v, 2) for v in got["metres"]], [1.5, 0.04, 0.75])
        self.assertEqual(run("check", str(self.dir / "abc_sign"))["errors"], 0)


if __name__ == "__main__":
    unittest.main()

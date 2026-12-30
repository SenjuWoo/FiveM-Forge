"""prop: doors, fans and screens that move, from the numbers of the way to the files of the game."""
import unittest

from support import Temp, needs, run

from fivemforge import rage
from fivemforge.assets import board, glb, moving
from fivemforge.clothing import skeleton as turns
from fivemforge.clothing.images import blank


def crate(path, *parts):
    """A .glb of boxes: (name, low corner, high corner)."""
    doc, nodes = glb.Doc(), []
    grey = doc.material("wood", plain=(0.4, 0.3, 0.2, 1))
    for name, lo, hi in parts:
        nodes.append(doc.node(name, mesh=doc.mesh(name, [board.part(doc, board.block(lo, hi), grey)])))
    return doc.save(path, nodes)


def chest(path):
    return crate(path, ("box", (-0.4, -0.25, 0.0), (0.4, 0.25, 0.4)), ("lid", (-0.4, -0.25, 0.4), (0.4, 0.25, 0.5)))


class Ways(unittest.TestCase):
    def test_a_turn_ends_where_it_began(self):
        frames, long, share = moving.spin(60)
        self.assertAlmostEqual(long, 1.0, 2)
        self.assertEqual((share[0], abs(share[-1])), (0.0, 1.0))
        self.assertEqual(frames, len(share))

    def test_a_door_starts_and_ends_softly(self):
        _, share = moving.eased(1.0)
        self.assertEqual((share[0], share[-1]), (0.0, 1.0))
        self.assertLess(share[1], 0.02)

    def test_a_lid_goes_up_whatever_edge_it_hangs_on(self):
        for edge, letter in (("back-bottom", "x"), ("front-bottom", "x"), ("left-bottom", "y"), ("right-bottom", "y")):
            p = moving.Piece({"name": "lid", "box": [[-0.4, -0.25, 0.4], [0.4, 0.25, 0.5]], "pivot": (0, 0, 0), "moves": True}, None, [], {})
            p.pivot = moving._hinge(p, edge)
            middle = tuple((a + b) / 2 - c for a, b, c in zip(*p.box, p.pivot))
            self.assertGreater(turns.rotate(moving._turned(moving._opens(p, letter), 60), middle)[2], middle[2], edge)


@needs("blender", "rage")
class Input(Temp):
    def test_what_it_refuses(self):
        box = chest(self.dir / "chest.glb")
        screen = board.build(self.dir / "screen.glb", blank(8, 8, (9, 9, 9, 255)).save(self.dir / "s.png"), 1.0, 1.0, "wall")
        for more, said in (
            (["spin", box, "--part", "lid", "--rpm", "0"], "turns a minute"),
            (["open", box, "--part", "lid", "--seconds", "0"], "seconds"),
            (["scroll", screen, "--speed", "0,0"], "does not move"),
            (["scroll", box, "--speed", "fast"], "is not 2 numbers"),
            (["film", box], "--sheet"),
            (["film", screen, "--sheet", "0x4"], "sheet"),
            (["scroll", box], "no material with a picture"),
            (["spin", self.dir / "none.glb"], "none.glb"),
        ):
            with self.subTest(more=more[2:]):
                got = run("prop", *map(str, more), "--out", str(self.dir / "out"), code=2)
                self.assertIn(said, got["error"] + got["fix"])
                self.assertFalse((self.dir / "out").exists())


@needs("blender", "rage")
class Made(Temp):
    def test_a_chest_opens_and_closes(self):
        out = self.dir / "a [b] ü"
        got = run("prop", "open", str(chest(self.dir / "chest.glb")), "--part", "lid", "--out", str(out), "--no-picture")
        self.assertEqual(got["clip"]["clips"], ["open", "close"])
        self.assertLess(got["read_back"]["degrees"], 0.05)
        self.assertGreater(got["size"][2], 0.85)  # the box holds the open lid too, or it disappears at the edge of the screen
        self.assertIn("PlayEntityAnim", got["code"])
        self.assertTrue((out / "client" / "chest.lua").is_file())
        theirs = self.write("other/stream/chest.ydr", "a file of somebody")
        run("prop", "open", str(self.dir / "chest.glb"), "--part", "lid", "--out", str(self.dir / "other"), "--no-picture", code=2)
        self.assertEqual(theirs.read_text(), "a file of somebody")

    def test_without_a_part_it_names_them(self):
        got = run("prop", "spin", str(chest(self.dir / "chest.glb")), "--out", str(self.dir / "o"), code=2)
        self.assertIn("box, lid", got["fix"])
        got = run("prop", "animate", str(self.dir / "chest.glb"), "--out", str(self.dir / "o"), code=2)
        self.assertIn("prop spin", got["next"])

    def test_the_glow_of_a_screen_runs_with_its_picture(self):
        sheet = blank(64, 32, (10, 10, 30, 255))
        for x in range(8, 24):  # partly bright: the bright part becomes a second layer
            for y in range(8, 24):
                sheet.blend(x, y, (255, 220, 0), 1.0)
        screen = board.build(self.dir / "screen.glb", sheet.save(self.dir / "s.png"), 1.0, 1.0, "wall", glow=True)
        got = run("prop", "film", str(screen), "--part", "picture", "--sheet", "2x1", "--out", str(self.dir / "s"), "--no-picture")
        rage.to_xml(self.dir / "s" / "stream" / "screen.ydr", self.dir / "x" / "screen.ydr.xml")
        text = (self.dir / "x" / "screen.ydr.xml").read_text(encoding="utf-8")
        self.assertIn("emissive", text)
        self.assertEqual(len(got["clip"]["clips"]), 2)
        got = run("prop", "film", str(screen), "--part", "nix", "--sheet", "2x1", "--out", str(self.dir / "t"), code=2)
        self.assertTrue(got["fix"].endswith(": picture"), got["fix"])


if __name__ == "__main__":
    unittest.main()

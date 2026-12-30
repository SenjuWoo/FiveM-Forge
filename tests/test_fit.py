"""Garments land where they belong, tattoos on the real body, muzzles on the end of the barrel, and clips of things are no emotes."""
import math
import unittest

from support import Temp, needs, run

from fivemforge import vanilla
from fivemforge.anims import ycd
from fivemforge.assets import board
from fivemforge.clothing import body, fit, skeleton, tattoo_view
from fivemforge.clothing.images import blank
from fivemforge.clothing.ydd import Geometry, texture_names, xml
from fivemforge.commands.anims import describe


def tube(radius, low, high, middle=(0.0, 0.0), around=24):
    """An open cylinder: (points, triangles)."""
    points = [(middle[0] + radius * math.cos(2 * math.pi * i / around), middle[1] + radius * math.sin(2 * math.pi * i / around), z)
              for z in (low, high) for i in range(around)]
    triangles = []
    for i in range(around):
        j = (i + 1) % around
        triangles += [i, j, around + i, j, around + j, around + i]
    return points, triangles


def installed():
    return bool(vanilla.ready())


class Hats(unittest.TestCase):
    def test_the_crown_counts_and_not_the_brim(self):
        crown, a = tube(0.13, 0.0, 0.2)
        brim, b = tube(0.30, 0.0, 0.01)
        points, triangles = crown + brim, a + [i + len(crown) for i in b]
        k, at, _ = fit.place(points, "p_head", None, 1.0, (0.0, 0.0, 0.0), True, triangles=triangles)
        placed = [tuple(v * k + m for v, m in zip(p, at)) for p in points]
        room = fit._inside(placed, triangles)
        self.assertGreater(len(room), 20)
        for (height, i), r in room.items():
            self.assertGreater(r, fit.SKULL[height][i], (height, i))
        self.assertLess(max(p[0] for p in placed[: len(crown)]), 0.13)  # and it is no bucket

    def test_a_hat_that_fits_stays(self):
        points, triangles = tube(0.125, 0.70, 0.845, (0.0, -0.013))
        k, at, said = fit.place(points, "p_head", None, 1.0, (0.0, 0.0, 0.0), True, triangles=triangles)
        self.assertEqual((k, said), (1.0, "already in place"))
        self.assertEqual([round(v, 6) for v in at], [0, 0, 0])


class Arms(unittest.TestCase):
    def test_gloves_and_sleeves_are_measured_from_fingertip_to_fingertip(self):
        points = [(x, y, z) for x in (-0.59, 0.59) for y in (-0.03, 0.03) for z in (-0.17, -0.05)]
        k, _, said = fit.place(points, "uppr", None, 1.0, (0.0, 0.0, 0.0), True)
        self.assertAlmostEqual(k, 1.0, 2, said)

    @unittest.skipUnless(installed(), "needs the index of the installed game")
    def test_the_arms_of_the_game_are_in_place(self):
        points = [p for ps, _, _ in body.parts("m")["uppr"] for p in ps]
        self.assertEqual(fit.place(points, "uppr", None, 1.0, (0.0, 0.0, 0.0), True)[2], "already in place")
        self.assertTrue(fit.on_the_body(points, "m"))
        self.assertFalse(fit.on_the_body([(x, y + 0.5, z) for x, y, z in points], "m"))


class Box(unittest.TestCase):
    def test_skinned_clothing_keeps_its_box_one_metre_higher(self):
        def box(rows):
            g = Geometry("cloth", [(0.0, 0.0, 0.0), (0.1, 0.0, 0.0), (0.0, 0.0, 0.2)], [(0.0, -1.0, 0.0)] * 3, [(0.0, 0.0)] * 3, [0, 1, 2], rows)
            text = xml("a", {"high": [g]}, texture_names("a"), "")
            return float(text.split('<BoundingBoxMax ')[1].split('z="')[1].split('"')[0])
        self.assertAlmostEqual(box([[(0, 1.0)]] * 3), 1.2, 4)
        self.assertAlmostEqual(box(None), 0.2, 4)


class Things(unittest.TestCase):
    def test_a_clip_of_a_prop_is_no_emote(self):
        n = 31
        turn = [(0.0, 0.0, math.sin(math.pi * i / 30), math.cos(math.pi * i / 30)) for i in range(n)]
        row = describe(ycd.Clip("fan", [(ycd.Motion(n, 1.0, {(4501, ycd.ROTATION): turn}), 0.0, 1.0, 1.0)]))
        self.assertEqual(row["body"], "object")
        self.assertNotIn("flag", row)
        self.assertIn("PlayEntityAnim", row["play_with"])
        self.assertTrue(row["loops"])


@unittest.skipUnless(installed(), "needs the index of the installed game")
class OnTheRealBody(unittest.TestCase):
    def test_a_design_lies_on_the_skin_where_the_map_says(self):
        for ped in "mf":
            for zone, uv, bone in (("ZONE_LEFT_ARM", [0.56, 0.47], "SKEL_L_Forearm"), ("ZONE_TORSO", [0.738, 0.6], "SKEL_Spine3")):
                got = tattoo_view._printed(ped, zone, uv, [0.05, 0.05], 0.0, "")
                centre = min(zip(got["uvs"], got["positions"]), key=lambda x: math.dist(x[0], (0.5, 0.5)))[1]
                place = skeleton.bones()[skeleton.index()[bone]][3]
                self.assertLess(math.dist(centre, place), 0.25, (ped, zone))

    def test_the_second_map_of_own_skin_is_that_of_the_game(self):
        chart = fit.body_map("m")
        for points, _, spots, _ in body.mapped("m"):
            for i in range(0, len(points), 97):
                zone = int(-spots[i][1] / 2)
                if 1.0 <= spots[i][0] <= 2.0:
                    self.assertLess(abs(chart.at(points[i], zone)[1] - spots[i][1]), 0.03)


def model(path, *parts):
    """A .obj out of tubes, without normals."""
    rows, base = [], 1
    for name, (points, triangles) in parts:
        rows += [f"o {name}", *(f"v {x:.5f} {z:.5f} {-y:.5f}" for x, y, z in points)]
        rows += [f"f {triangles[i] + base} {triangles[i + 1] + base} {triangles[i + 2] + base}" for i in range(0, len(triangles), 3)]
        base += len(points)
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


@needs("blender", "rage")
class Made(Temp):
    def test_a_mesh_without_normals_is_round(self):
        got = run("clothing", "model", str(model(self.dir / "band.obj", ("band", tube(0.125, 0.70, 0.80, (0.0, -0.013))))), "--slot", "hat", "--out",
                  str(self.dir / "c"), "--no-picture")
        self.assertIn("no normals", " ".join(got["notes"]))
        self.assertNotIn("error", got)

    def test_the_muzzle_sits_on_the_barrel(self):
        def along(p):  # a tube along x, 6 cm above the middle
            return p[2], p[1], p[0]
        points, triangles = tube(0.012, 0.0, 0.8)
        box, more = tube(0.05, -0.15, 0.0)
        gun = model(self.dir / "gun.obj", ("barrel", ([along(p) for p in points], triangles)), ("grip", ([(x + 0.1, y, z) for x, y, z in box], more)))
        got = run("weapon", "new", "WEAPON_FIT", "--like", "carbinerifle", "--model", str(gun), "--out", str(self.dir / "w"))
        self.assertIn("Gun_Muzzle", got["model"]["bones_moved"])
        self.assertIn("end of the barrel", " ".join(got["model"]["notes"]))

    def test_a_file_without_a_skeleton_is_no_crash(self):
        fan = board.build(self.dir / "fan.glb", blank(8, 8, (9, 9, 9, 255)).save(self.dir / "p.png"), 1.0, 1.0, "wall")
        got = run("anim", "convert", str(fan), "--dict", "me@fan", "--out", str(self.dir / "a"), code=2)
        self.assertIn("holds no person", got["error"])


if __name__ == "__main__":
    unittest.main()

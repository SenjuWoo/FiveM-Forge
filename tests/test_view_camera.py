import math
import unittest

from fivemforge.maps import geo, view
from fivemforge.util import ForgeError

LO, HI = (-10.0, -5.0, -3.0), (10.0, 5.0, 3.0)
BASE, TURN = (500.0, -900.0, 30.0), (0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4))


class Camera(unittest.TestCase):
    def test_own_coordinates_stay(self):
        self.assertEqual(view.own_space((1, 2, 0), (3, 2, 0), LO, HI, BASE, TURN), ((1, 2, 0), (3, 2, 0), "interior"))

    def test_map_coordinates_are_turned_into_the_interior(self):
        own = [(4.0, 2.0, 1.0), (8.0, -3.0, 0.0)]
        eye, look, space = view.own_space(*[geo.add(BASE, geo.rotate(TURN, p)) for p in own], LO, HI, BASE, TURN)
        self.assertEqual(space, "map")
        for got, want in zip((eye, look), own):
            for a, b in zip(got, want):
                self.assertAlmostEqual(a, b, places=4)

    def test_a_camera_far_from_both_is_refused(self):
        with self.assertRaises(ForgeError):
            view.own_space((9000, 9000, 0), None, LO, HI, BASE, TURN)

    def test_a_stand_in_around_the_camera_is_found(self):
        q = (0.0, 0.0, 0.0, 1.0)
        placed = [("a", (0, 0, 0), q), ("b", (5, 0, 0), q), ("real", (0, 0, 0), q)]
        sizes = {"a": [(-1, -1, -1), (1, 1, 1)], "b": [(-1, -1, -1), (1, 1, 1)], "real": None}
        self.assertEqual(view.around((0.5, 0, 0), placed, sizes), [0])

    def test_only_large_objects_outside_that_reach_in_are_left_out(self):
        q, big, small = (0.0, 0.0, 0.0, 1.0), [(-15, -15, -5), (15, 15, 5)], [(-1, -1, -1), (1, 1, 1)]
        placed = [("big", (0, 0, 0), q), ("big", (0, 0, 0), q), ("small", (0, 0, 0), q), ("big", (90, 0, 0), q)]
        self.assertEqual(view.through(placed, 1, {"big": big, "small": small}, LO, HI), [1])


if __name__ == "__main__":
    unittest.main()

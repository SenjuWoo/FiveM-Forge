"""minimap: the map picture cut into the tiles of the game, joined again, with postal codes."""
import json
import re
import unittest

from support import Temp, needs, run

from fivemforge import data, guides
from fivemforge.clothing import images

PLACES = {"park": (195.0, -934.0, (255, 0, 0)), "airport": (-1037.0, -2737.0, (0, 255, 0)), "north": (-275.0, 6635.0, (0, 0, 255)), "desert": (2440.0, 3100.0, (255, 255, 0))}


def pixel(x: float, y: float, per_metre: float) -> tuple[int, int]:
    return round((x + 4140) * per_metre), round((8400 - y) * per_metre)


@needs("rage", "texconv")
class Tiles(Temp):
    def painted(self, width: int = 600, clear: int = 0):
        """A grey map with a coloured spot at every place; the first rows stay transparent."""
        img = images.blank(width, width * 3 // 2, (40, 40, 40, 255))
        img.data[:clear * width * 4] = bytes(clear * width * 4)
        for x, y, colour in PLACES.values():
            px, py = pixel(x, y, width / 9000)
            for dy in range(-6, 7):
                for dx in range(-6, 7):
                    img.blend(px + dx, py + dy, colour, 1.0)
        return img.save(self.dir / "map.png")

    def near(self, got, colour):
        self.assertLess(max(abs(a - b) for a, b in zip(got, colour)), 40, (tuple(got), colour))

    def test_every_place_is_where_the_game_looks_for_it(self):
        out = self.dir / "my_map"
        got = run("minimap", "tiles", self.painted(clear=100), "--out", out, "--size", "1024", code=0)
        self.assertEqual((got["tiles"], len(list((out / "stream").glob("*.ytd")))), (13, 13))
        self.assertIn("11%", got["empty"])
        for name, size in (("minimap_sea", 1024), ("minimap", 512)):
            for x, y, colour in PLACES.values():
                px, py = pixel(x, y, size / 4500)
                tile = images.load(out / "stream" / f"{name}_{py // size}_{px // size}.ytd")
                self.assertEqual((tile.width, tile.height), (size, size))
                i = (py % size * size + px % size) * 4
                self.near(tile.data[i:i + 3], colour)
        self.assertEqual(images.load(out / "stream/minimap_sea_0_0.ytd").data[3], 0)     # the game draws its sea there
        self.assertEqual(images.load(out / "stream/minimap_0_0.ytd").data[3], 255)
        self.assertEqual(run("check", out)["findings"], [])
        self.assertIn("--force", run("minimap", "tiles", self.dir / "map.png", "--out", out, code=2)["fix"])

        run("minimap", "picture", out, "--out", self.dir / "again.png", code=0)
        again = images.load(self.dir / "again.png")
        for x, y, colour in PLACES.values():
            px, py = pixel(x, y, 1024 / 4500)
            i = (py * again.width + px) * 4
            self.near(again.data[i:i + 3], colour)

    def test_a_picture_of_a_part_of_the_map(self):
        town = images.blank(200, 200, (200, 100, 0, 255)).save(self.dir / "town.png")
        out = self.dir / "town_map"
        run("minimap", "tiles", town, "--out", out, "--size", "1024", "--shows", "-1000", "0", "1000", "-2000", code=0)
        tile = images.load(out / "stream/minimap_sea_2_0.ytd")
        for x, y, seen in ((0, -1000, 255), (-1100, -1000, 0), (300, -2100, 0), (300, -1900, 255)):
            px, py = pixel(x, y, 1024 / 4500)
            self.assertEqual(tile.data[((py - 2048) * 1024 + px) * 4 + 3], seen, (x, y))

    def test_bad_input_is_explained(self):
        square = images.blank(64, 64, (9, 9, 9, 255)).save(self.dir / "square.png")
        out = self.dir / "m"
        self.assertIn("--shows", run("minimap", "tiles", square, "--out", out, code=2)["fix"])
        for shows in (("1", "0", "0", "1"), ("9000", "0", "9900", "-900"), ("-9000000", "9000000", "9000000", "-9000000")):
            run("minimap", "tiles", square, "--out", out, "--shows", *shows, code=2)
        run("minimap", "tiles", self.dir / "none.png", "--out", out, code=2)
        run("minimap", "picture", self.dir, "--out", self.dir / "a.png", code=2)
        for text in ("{", "[]", '[{"x": 1}]', '{"a": 1}'):
            self.assertIn("postals", str(run("minimap", "tiles", square, "--out", out, "--postals", self.write("postals.json", text), code=2)).lower())
        self.assertFalse(out.exists())

    @needs("browser", "sim")
    def test_postal_codes(self):
        codes = [{"code": 8000 + n, "X": x, "Y": y} for n, (x, y, _) in enumerate(PLACES.values())] + [{"code": "<b>&", "x": 360.0, "y": -300.0}]
        out = self.dir / "postal_map"
        got = run("minimap", "tiles", self.painted(), "--out", out, "--postals", self.write("postals.json", json.dumps(codes)), code=0)
        self.assertEqual(got["postals"]["count"], 5)
        tile = images.load(out / "stream/minimap_sea_2_0.ytd")
        px, py = pixel(195.0, -934.0, 2048 / 4500)
        half = round(got["postals"]["text_height_m"] * 2048 / 4500)
        white = sum(min(tile.data[(y * 2048 + x) * 4:(y * 2048 + x) * 4 + 3]) > 200 for y in range(py - 4096 - half, py - 4096 + half) for x in range(px - 2 * half, px + 2 * half))
        self.assertGreater(white, half * 4)
        self.assertEqual(run("check", out)["findings"], [])
        self.assertEqual(run("test", out)["failed"], 0)
        self.assertEqual(json.loads((out / "postals.json").read_text())[0], {"code": "8000", "x": 195.0, "y": -934.0})


class Scaleforms(unittest.TestCase):
    def test_methods_of_the_movies(self):
        """Read from the movies of the game; the methods the guides use are among them."""
        got = run("data", "scaleforms", "instructional_buttons", "SET_DATA_SLOT", code=0)
        self.assertIn(["instructional_buttons", "SET_DATA_SLOT", "a list of values"], got["rows"])
        self.assertEqual(run("data", "scaleforms", "countdown", code=0)["rows"][0][0], "countdown")
        rows = {(r[0], r[1]): r[2] for r in data.table("scaleforms").rows}
        self.assertEqual(rows["countdown", "SET_MESSAGE"], "newString, r, g, b, isMP")
        self.assertIn(("minimap", "SETUP_HEALTH_ARMOUR"), rows)
        for topic in ("minimap-scaleform", "text", "hud"):
            body = guides.guides()[topic]["body"]
            movies = {name for name, _ in rows if f"'{name}'" in body}
            for method in re.findall(r"'([A-Z]+_[A-Z_]+)'", body):
                if any(m == method for _, m in rows):
                    self.assertTrue(any((movie, method) in rows for movie in movies), f"{topic}: {method}")


if __name__ == "__main__":
    unittest.main()

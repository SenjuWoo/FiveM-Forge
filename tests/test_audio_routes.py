"""Podcasts, radio stations, car sound parts and the sound of a game car each have their own tools and guides."""
from support import Temp, run


class AudioRoutes(Temp):
    def test_requests(self):
        for request, command in (
            ("make a podcast player", "fivemforge new podcast <name>"),
            ("listen to podcasts in the car", "fivemforge new podcast <name>"),
            ("I need an audiobook player", "fivemforge new podcast <name>"),
            ("custom radio station", "fivemforge new radio <name>"),
            ("my own radio station", "fivemforge new radio <name>"),
        ):
            with self.subTest(request):
                result = run("plan", request, code=0)
                runs = [s.get("run", "") for s in result["steps"]]
                self.assertIn(command, runs, result["route"])

    def test_car_sound_parts_route_to_the_engine_with_a_look_at_the_car(self):
        for request in ("my car needs turbo sound and exhaust pops", "blow off valve sound on my car", "exhaust crackle for my car", "supercharger whine for my car"):
            with self.subTest(request):
                result = run("plan", request, code=0)
                runs = [s.get("run", "") for s in result["steps"]]
                self.assertEqual("vehicle-sound", result["route"])
                self.assertIn("fivemforge audio car <game car>", runs)
                engine = next(r for r in runs if r.startswith("fivemforge audio engine "))
                self.assertIn("turbo", engine)
                self.assertIn("dump", engine)

    def test_guides_name_the_new_parts_and_player(self):
        engine = run("guide", "engine-sound", code=0)["text"]
        for word in ("audio car", "turbo.wav", "supercharger.wav", "induction.wav", "gears.wav", "dump.wav", "pops.wav", "startup.wav", "shutdown.wav"):
            self.assertIn(word, engine)
        audio = run("guide", "audio#music-and-radio", code=0)["text"]
        self.assertIn("new podcast", audio)
        self.assertIn("audio car", audio)

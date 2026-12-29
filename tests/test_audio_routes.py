"""Podcasts, radio stations, car sound parts and the sound of a game car each have their own tools and guides."""
from support import Temp, run


class AudioRoutes(Temp):
    def test_requests(self):
        for request, command in (
            ("make a podcast player", "fivemforge new podcast <name>"),
            ("listen to podcasts in the car", "fivemforge new podcast <name>"),
            ("I need an audiobook player", "fivemforge new podcast <name>"),
            ("car radio where players paste a youtube link", "fivemforge new radio <name>"),
            ("play music in the club", "fivemforge new radio <name>"),
        ):
            with self.subTest(request):
                result = run("plan", request, code=0)
                runs = [s.get("run", "") for s in result["steps"]]
                self.assertIn(command, runs, result["route"])

    def test_the_station_on_the_wheel(self):
        for request in ("custom radio station", "my own radio station", "i want my own station in the cars like radio los santos", "put my mp3 files on the car radio wheel", "radio station with dj and ads for my server",
                        "Ich will einen eigenen Radiosender im Auto", "eigene musik im autoradio", "quiero una emisora de radio propia en el coche", "crear emisora de radio con mis canciones", "make radio with my songs in gta wheel pls"):
            with self.subTest(request):
                result = run("plan", request, code=0)
                self.assertIn("fivemforge audio radio new", " ".join(s.get("run", "") for s in result["steps"]), result["route"])
        self.assertEqual(run("plan", "add a song to my radio station", code=0)["route"], "radio-songs")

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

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

    def test_everything_else_that_sounds(self):
        for route, requests in {
            "interior-sound": ("my interior has no echo", "reverb in my mlo", "nachhall in meinem mlo", "reverberacion en mi mlo", "hear the street inside my interior"),
            "place-sound": ("birds in the park", "ocean waves sound at the beach", "a humming fridge sound in my shop", "vogelgezwitscher im park", "sonido de olas en la playa"),
            "siren-sound": ("custom police siren sounds", "wail and yelp for my police car", "eigene sirene fuer polizeiauto", "sonido de sirena propio", "custom horn for the fire truck"),
            "radio-speaker": ("radio in a shop", "a gta radio station in my club", "music box players can put down", "radio im laden", "radio en la tienda"),
            "game-sound-file": ("convert awc to wav", "extract a sound from gta", "sound aus gta exportieren", "extraer un sonido del juego"),
            "radio-talk": ("talk show from text", "dj who talks on my radio", "radiowerbung aus text", "locutor para mi emisora"),
            "radio-icon": ("icon for my radio station", "logo on the radio wheel", "bild fuer meinen radiosender", "icono para mi emisora"),
        }.items():
            for request in requests:
                with self.subTest(request):
                    self.assertEqual(run("plan", request, code=0)["route"], route)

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

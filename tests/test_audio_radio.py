"""A station on the radio wheel: from sound files to the wheel, and every way it can be broken."""
import json
import math
import struct
from unittest import mock

from support import Temp, needs, run

from fivemforge.audio import radio, rel, songbank, stations, tracks, wave
from fivemforge.audio.wave import Sound
from fivemforge.resources import Resource


def song(path, seconds=1.2, hz=440, level=0.3, channels=2, rate=44100):
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(seconds * rate)
    data = b"".join(struct.pack("<h", int(32000 * level * math.sin(6.2832 * (hz + 7 * c) * i / rate))) for i in range(n) for c in range(channels))
    head = struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * 2 * channels, 2 * channels, 16)
    path.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + head + b"data" + struct.pack("<I", len(data)) + data)
    return path


class Programme(Temp):
    def rows(self, **count):
        return [{"id": f"{k}{i}", "kind": k} for k, n in count.items() for i in range(n)]

    def ids(self, **count):
        return [t["id"] for t in radio.programme(self.rows(**count))]

    def test_breaks_come_after_two_songs_and_everything_is_heard(self):
        self.assertEqual(self.ids(song=4, talk=1, jingle=1, advert=1), ["song0", "song1", "talk0", "jingle0", "song2", "song3", "advert0", "jingle0"])
        for count in ({"song": 1, "talk": 5, "advert": 3, "jingle": 2}, {"song": 9, "talk": 7, "advert": 9}, {"song": 3, "jingle": 6}, {"talk": 3, "jingle": 1}, {"jingle": 2}, {"song": 2, "advert": 3}):
            with self.subTest(count):
                self.assertEqual(set(self.ids(**count)), {t["id"] for t in self.rows(**count)})

    def test_folders_say_what_files_are(self):
        root = self.dir / "in"
        want = {"a.wav": "song", "ads/b.wav": "advert", "Jingles/c.wav": "jingle", "rock/talk/d.wav": "talk", "Werbung/e.wav": "advert", "my best/f.wav": "song"}
        for name in want:
            song(root / name, 0.01)
        self.assertEqual({f.relative_to(root).as_posix(): k for f, k in radio.collect([root])}, want)
        self.assertEqual([k for _, k in radio.collect([root / "ads"])], ["advert"])
        self.assertEqual({k for _, k in radio.collect([root], "talk")}, {"talk"})

    def test_ten_numbered_files_keep_their_order(self):
        for i in (1, 2, 10):
            song(self.dir / f"m/{i} x.wav", 0.01)
        self.assertEqual([f.name for f, _ in radio.collect([self.dir / "m"])], ["1 x.wav", "2 x.wav", "10 x.wav"])


@needs("rage", "ffmpeg")
class Station(Temp):
    def setUp(self):
        super().setUp()
        self.music, self.res = self.dir / "music", self.dir / "night_fm"
        song(self.music / "01 The Gate - North Star.wav")
        song(self.music / "low.wav", hz=220, level=0.05)
        song(self.music / "talk/hello.wav", 0.8, 300)
        song(self.music / "jingles/id.wav", 0.5, 900)

    def make(self, *more, code=0):
        return run("audio", "radio", "new", self.res, self.music, "--label", "Night Drive FM", *more, code=code)

    def lint(self):
        return {(f["rule"], f["level"]) for f in run("check", self.res)["findings"] if f["rule"].startswith("AUDIO")}

    def test_a_folder_of_music_becomes_a_station(self):
        got = self.make("--genre", "rock")
        self.assertEqual(got["programme"]["items"], ["01_the_gate_north_star", "low", "hello", "id"])
        d = stations.read(Resource(self.res))
        station = next(iter(d["stations"].values()))
        self.assertEqual((station["name"], station["genre"], station["flags"]), ("RADIO_NIGHT_DRIVE_FM", 1, 0xAA9009AA))  # in capitals: the wheel compares letters
        self.assertGreaterEqual(station["wheel"], 30000)
        self.assertEqual([len(x["sounds"]) for x in d["lists"].values()], [4])
        for row in got["added"]["items"]:
            self.assertAlmostEqual(row["lufs"][1], -10, delta=1.6, msg=row)
        talk = run("audio", "info", next(self.res.glob("*_radio/hello.awc")), code=0)
        north = run("audio", "info", next(self.res.glob("*_radio/01_*.awc")), code=0)
        self.assertEqual((talk["channels"], north["channels"], north["rate"], north["length_s"]), ("mono", "stereo", 48000, 1.2))
        first = json.loads((self.res / "radio.json").read_text(encoding="utf-8"))["stations"][0]["tracks"][0]
        self.assertEqual((first["title"], first["artist"]), ("North Star", "The Gate"))
        self.assertEqual([float(m["value"]) for m in north["marks"]["items"]], [first["text"]])
        self.assertLess(first["text"], 2 ** 24)
        self.assertEqual(run("check", self.res, code=0)["findings"], [])
        checked = run("audio", "check", self.res, code=0)
        self.assertEqual((checked["findings"], checked["tracks"], checked["stations"]), ([], 4, [{"station": "RADIO_NIGHT_DRIVE_FM", "tracks": 4}]))
        self.assertIn("audio check", run("audio", "info", self.res, code=0)["note"])
        self.assertTrue((self.res / ".forge/radio.png").is_file())
        listed = run("audio", "radio", "list", self.res, code=0)
        self.assertEqual((listed["added_stations"], listed["stations"]["items"][0]["label"]), (1, "Night Drive FM"))

    def test_songs_come_and_go_and_a_second_station_joins(self):
        self.make("--order", "shuffle")
        d = stations.read(Resource(self.res))
        self.assertEqual(sorted((x["category"], len(x["sounds"])) for x in d["lists"].values()), [(1, 1), (2, 2), (5, 1)])
        self.assertEqual(next(iter(d["stations"].values()))["flags"], 0xAA80060A)  # jingles where adverts would be
        lua = self.res / "client/main.lua"
        lua.write_text(lua.read_text(encoding="utf-8") + "-- mine\n", encoding="utf-8")
        spot = song(self.dir / "spot.wav", 0.6, 500)
        run("audio", "radio", "add", self.res, spot, "--as", "advert", code=0)
        gone = run("audio", "radio", "remove", self.res, "North Star", code=0)
        self.assertEqual(gone["removed"], ["North Star"])
        self.assertEqual(sorted(p.stem for p in self.res.glob("*_radio/*.awc")), ["hello", "id", "low", "spot"])
        two = run("audio", "radio", "new", self.res, spot, "--label", "Second One", "--as", "song", "--only", code=0)
        self.assertEqual([s["label"] for s in two["stations"]], ["Night Drive FM", "Second One"])
        self.assertIn("RADIO_02_POP", (self.res / "data/radio.lua").read_text(encoding="utf-8"))
        self.assertTrue(lua.read_text(encoding="utf-8").endswith("-- mine\n"))
        self.assertIn("--station", run("audio", "radio", "add", self.res, spot, code=2)["fix"])
        run("audio", "radio", "remove", self.res, "--station", "second one", code=0)
        self.assertEqual(run("audio", "check", self.res, code=0)["findings"], [])

    def test_a_bank_with_the_lock_of_the_game_can_be_written_again(self):
        self.make()
        x = self.dir / "x/low.awc.xml"
        run("asset", "xml", next(self.res.glob("*_radio/low.awc")), "--out", x.parent, code=0)
        x = next(x.parent.rglob("*.awc.xml"))
        text = x.read_text(encoding="utf-8")
        x.write_text(text.replace("<MultiChannel ", '<WholeFileEncrypt value="True" />\n<MultiChannel ', 1), encoding="utf-8")
        run("asset", "bin", x, "--out", self.dir / "back", code=0)
        self.assertEqual(run("audio", "info", next((self.dir / "back").rglob("*.awc")), code=0)["channels"], "stereo")

    @needs("sim")
    def test_the_spec_passes(self):
        self.make()
        self.assertEqual(run("test", self.res, code=0)["failed"], 0)

    def test_a_title_changed_by_hand_arrives(self):
        self.make()
        p = self.res / "radio.json"
        p.write_text(p.read_text(encoding="utf-8").replace("North Star", "It's \\\"North\\\""), encoding="utf-8")
        run("audio", "radio", "update", self.res, code=0)
        self.assertIn("It", (self.res / "data/radio.lua").read_text(encoding="utf-8"))
        self.assertEqual(run("check", self.res, code=0)["findings"], [])
        p.write_text(p.read_text(encoding="utf-8").replace('"programme"', '"programm"'), encoding="utf-8")
        self.assertIn("shuffle", run("audio", "radio", "update", self.res, code=2)["fix"])
        p.write_text("{", encoding="utf-8")
        self.assertIn("comma", run("audio", "radio", "update", self.res, code=2)["fix"])

    def test_wrong_calls_say_what_is_right(self):
        self.assertIn("audio radio new resources/my_radio", run("audio", "radio", "new", self.music, code=2)["next"])
        self.assertIn("my_radio", run("audio", "radio", self.music, code=2)["next"])
        self.assertIn("nonsense", run("audio", "radio", "nonsense", code=2)["error"])
        self.assertIn("audio radio new", run("audio", "radio", "add", self.dir / "other", self.music, code=2)["next"])
        song(self.music / "silence.wav", 0.5, level=0)
        self.assertIn("silent", self.make(code=2)["error"])
        self.assertFalse(list(self.res.rglob("*.awc")))  # nothing half made stays
        (self.music / "silence.wav").unlink()
        self.make()
        self.assertIn("audio radio add", self.make(code=2)["next"])
        self.assertIn("nothing left", run("audio", "radio", "remove", self.res, "North Star", "low", "hello", "id", code=2)["error"])
        self.assertIn("North Star", run("audio", "radio", "remove", self.res, "xyz", code=2)["fix"])

    def test_broken_stations_are_found(self):
        self.make()
        lua = self.res / "data/radio.lua"
        text = lua.read_text(encoding="utf-8")
        lua.write_text(text.replace("RADIO_NIGHT_DRIVE_FM", "RADIO_OTHER"), encoding="utf-8")
        self.assertEqual(self.lint(), {("AUDIO-RADIO-TEXT", "warning")})
        lua.write_text(text, encoding="utf-8")
        next(self.res.glob("*_radio/low.awc")).unlink()
        found = run("audio", "check", self.res, code=1)["findings"]
        self.assertTrue(any(f["rule"] == "AUDIO-RADIO" and "the bank" in f["message"] for f in found), found)
        game = next(self.res.glob("data/*.dat151.rel"))
        game.write_bytes(game.read_bytes().replace(b"RADIO_NIGHT_DRIVE_FM", b"radio_night_drive_fm"))
        self.assertIn(("AUDIO-RADIO-NAME", "error"), self.lint())
        manifest = self.res / "fxmanifest.lua"
        manifest.write_text(manifest.read_text(encoding="utf-8").replace("'AUDIO_GAMEDATA'", "'AUDIO_SOUNDDATA'"), encoding="utf-8")
        self.assertIn(("AUDIO-CRASH", "error"), self.lint())


class Server(Temp):
    def test_too_many_stations_and_one_name_twice(self):
        def many(count, name="RADIO_{}"):
            return lambda res: [{"name": name.format(res.name.upper() + str(i))} for i in range(count)]
        two = [Resource(self.resource(n, {"client.lua": "print('x')"})) for n in ("one", "two")]
        for count, level in ((4, None), (5, "warning"), (6, "error")):
            with mock.patch.object(stations, "own", many(count)):
                self.assertEqual([f[6] for f in stations.across(two)], [level] if level else [])
        with mock.patch.object(stations, "own", many(1, "RADIO_SAME")):
            self.assertEqual([f[1] for f in stations.across(two)], ["AUDIO-RADIO-NAME"])

    def test_a_file_that_is_no_rel_gives_nothing(self):
        for raw in (b"", b"abc", b"\0" * 40, b"\xff" * 64):
            p = self.dir / "x.rel"
            p.write_bytes(raw)
            self.assertEqual(rel.items(p), [])


@needs("ffmpeg")
class Loudness(Temp):
    def test_quiet_files_and_empty_ends(self):
        t = tracks.read(song(self.dir / "a.wav", 2, level=0.2))
        self.assertAlmostEqual(t.lufs[1], -10, delta=0.6)
        self.assertLessEqual(t.peak_db, -1.0)
        data = t.channels[0].data
        empty = type(data)("h", [0])
        wave.write(self.dir / "b.wav", Sound(48000, empty * 48000 + data + empty * 24000))
        cut = tracks.read(self.dir / "b.wav")
        self.assertEqual([round(x, 1) for x in cut.cut], [1.0, 0.5])
        self.assertEqual((len(cut.channels), len(songbank.curve(cut))), (2, 860))

    def test_titles_from_file_names(self):
        for name, want in (("03 The Gate - North Star.mp3", ("North Star", "The Gate")), ("my_song.ogg", ("my song", "")), ("99.wav", ("99", "")), ("7 Days.wav", ("7 Days", "")), ("7. Days.wav", ("Days", ""))):
            self.assertEqual(tracks.tags(self.dir / name), want)

"""What a station gets besides songs: a spoken piece from a text, and a picture on the wheel."""
import struct
import unittest
from unittest import mock

from test_audio_radio import song

from support import Temp, needs, run

from fivemforge.audio import icon, local, show, wave
from fivemforge.util import ForgeError

TEXT = """# a note
title: Night: Talk / One
Anna (calm young woman): Good evening.
Ben (old "mechanic"): Is this thing on?
[pause 1,5]
[door.wav]
It is on.
Anna: Then it is 10:30.
"""


class Voices(unittest.TestCase):
    def test_a_description_becomes_a_ready_voice(self):
        for said, language, start in (("calm young woman", "English", ("af_", "bf_")), ("tired policeman", "English", ("am_",)), ("af_sky", "English", ("af_sky",)),
                                      ("alter Mann", "Italian", ("im_nicola",)), ("Sprecherin, Frau", "Spanish", ("ef_dora",))):
            self.assertTrue(local.ready_voice(said, language, 7).startswith(start), said)
        self.assertNotEqual(local.ready_voice("", "English", 1), local.ready_voice("", "English", 2))
        with self.assertRaises(ForgeError):
            local.ready_voice("", "Klingon", 1)


class Text(Temp):
    def test_reading(self):
        song(self.dir / "door.wav", 0.2)
        s = show.read(self.write("late.txt", TEXT))
        self.assertEqual((s.title, s.voices), ("Night: Talk / One", {"anna": "calm young woman", "ben": "old 'mechanic'"}))
        self.assertEqual([(p.who, p.text) for p in s.lines], [("Anna", "Good evening."), ("Ben", "Is this thing on?"), ("Ben", "It is on."), ("Anna", "Then it is 10:30.")])
        self.assertEqual([p for p in s.parts if not isinstance(p, show.Line)], [1.5, self.dir / "door.wav"])
        self.assertEqual(show.file_name(s.title), "Night Talk One")

    def test_what_is_wrong_is_said_with_its_line(self):
        for text, word in (("", "nothing to say"), ("# only a note\n", "nothing to say"), ("Anna: hi\n[bang.wav]\n", "line 2: no file bang.wav"), ("Anna: ...\n", "line 1"), ("Anna: a\n[pause 90]\n", "line 2: a pause")):
            with self.subTest(text), self.assertRaisesRegex(ForgeError, word):
                show.read(self.write("x.txt", text))
        with self.assertRaisesRegex(ForgeError, "no file"):
            show.read(self.dir / "none.txt")

    def test_without_a_voice_model_the_lines_to_record_are_named(self):
        path = self.write("late.txt", "Anna: One.\nBen: Two words.\n")
        song(self.dir / "late/01.wav", 0.3, channels=1)
        with mock.patch.object(local, "ready", return_value={}), self.assertRaises(ForgeError) as e:
            show.speak(show.read(path), path)
        self.assertIn("late/02.wav is \"Two words.\"", e.exception.fix)
        self.assertIn("1 of 2 lines", str(e.exception))

    def test_a_model_gets_one_voice_for_each_speaker(self):
        path, asked = self.write("late.txt", "Anna (calm): One.\nBen: (laughs) Two.\nAnna: Three.\n"), []

        def make(wishes):
            asked.extend(wishes)
            return {w.name: [(wave.read(song(self.dir / "v.wav", 0.4, channels=1, rate=32000))[0], {"made_by": "a model", "judged": "PASS"})] for w in wishes}

        with mock.patch.object(local, "ready", return_value={"speech": True, "sfx": True}), mock.patch.object(local, "make", make):
            s, said = show.speak(show.read(path), path)
        self.assertEqual([(w.voice, bool(w.speaker)) for w in asked if w.speaker], [("calm", True), ("", True), ("calm", True)])
        spoken = [w for w in asked if w.speaker]
        self.assertTrue(spoken[0].seed == spoken[2].seed != spoken[1].seed)
        self.assertEqual([r["line"] for r in said], [1, 2, 3])
        self.assertGreater(s.seconds, 4 * 0.4)


@needs("rage", "ffmpeg")
class Talk(Temp):
    def test_recordings_become_a_piece_of_the_programme(self):
        song(self.dir / "music/one.wav")
        res = self.dir / "night_fm"
        run("audio", "radio", "new", res, self.dir / "music", code=0)
        path = self.write("late.txt", "title: Late Talk\nAnna: One.\nBen: Two.\n")
        for i in (1, 2):
            song(self.dir / f"late/0{i}.wav", 0.5, 200 * i, channels=1)
        got = run("audio", "radio", "talk", res, path, code=0)
        self.assertEqual([r["made_by"] for r in got["spoken"]["items"]], ["recording 01.wav", "recording 02.wav"])
        run("audio", "radio", "talk", res, path, code=0)  # the same title replaces, it is not there twice
        tracks = run("audio", "radio", "list", res, code=0)["stations"]["items"][0]["tracks"]["items"]
        self.assertEqual([(t["title"], t["kind"]) for t in tracks if t["kind"] == "talk"], [("Late Talk", "talk")])
        self.assertEqual(run("check", res, code=0)["findings"], [])
        song(self.dir / "Mine.wav")
        self.write("late.txt", "title: Mine\nAnna: One.\nBen: Two.\n")
        self.assertIn("not made by the forge", run("audio", "radio", "talk", res, path, code=2)["error"])
        self.assertIn("show.txt", run("audio", "radio", "talk", res, code=2)["next"])
        self.write("late.txt", "title: Night Owls\nAnna: One.\nBen: Two.\n")  # without a station it starts one
        got = run("audio", "radio", "talk", self.dir / "owls", path, code=0)
        self.assertEqual([(s["label"], s["talks"]) for s in got["stations"]], [("Night Owls", 1)])
        self.assertEqual(run("audio", "check", self.dir / "owls", code=0)["findings"], [])
        self.assertIn("not a radio", run("audio", "radio", "talk", self.dir / "music", path, code=2)["error"])

    def test_a_silent_station_is_a_place_for_a_page(self):
        res = self.dir / "web_fm"
        self.assertIn("without music", run("audio", "radio", "new", res, self.dir, "--silent", code=2)["error"])
        got = run("audio", "radio", "new", res, "--silent", "--label", "Web FM", code=0)
        self.assertEqual(got["next"][0], "fivemforge new radio my_radio --set wheel=RADIO_WEB_FM")
        self.assertEqual(run("check", res, code=0)["findings"], [])
        self.assertEqual(run("audio", "check", res, code=0)["findings"], [])


@needs("sim")
class Page(Temp):
    def test_it_plays_while_the_wheel_stands_on_its_place(self):
        run("new", "radio", "web_radio", "--out", self.dir, "--set", "wheel=RADIO_WEB_FM", code=0)
        self.assertEqual(run("test", self.dir / "web_radio", code=0)["failed"], 0)
        self.assertEqual(run("check", self.dir / "web_radio", code=0)["findings"], [])


def tag(number, body):
    return struct.pack("<HI", number << 6 | 63, len(body)) + body


def display(*stations):
    """A display file with one picture for each station, laid out as in the game."""
    out = tag(9, b"\0\0\0")
    for i, name in enumerate(stations):
        first, texture = 10 + 3 * i, f"gta_radio_{i}_128".encode()
        out += tag(1009, struct.pack("<HHH", first, 0, 1) + bytes([len(texture)]) + texture + bytes([len(texture) + 4]) + texture + b".dds" + struct.pack("<HH", 128, 128))
        out += tag(22, struct.pack("<H", first + 1) + b"\0" + b"\x01\x41" + struct.pack("<H", first) + b"\0\0\0\0")
        out += tag(39, struct.pack("<HH", first + 2, 1) + struct.pack("<H", 26 << 6 | 5) + b"\x06" + struct.pack("<HH", 1, first + 1) + b"\0\0\0\0")
        out += tag(56, struct.pack("<HH", 1, first + 2) + name.encode() + b"\0")
    out += tag(12, b"code") + b"\0\0"
    head = b"\0" + struct.pack("<HH", 30 << 8, 1)
    return b"GFX\x08" + struct.pack("<I", 8 + len(head) + len(out)) + head + out


class Wheel(Temp):
    def test_a_picture_comes_and_goes(self):
        old = display("RADIO_01_A", "RADIO_02_B")
        self.assertEqual(sorted(icon.pictures(old)), ["RADIO_01_A", "RADIO_02_B"])
        new = icon.added(old, "RADIO_NIGHT_FM", "forge_radio_night_fm")
        self.assertEqual(icon.pictures(new)["RADIO_NIGHT_FM"], "forge_radio_night_fm")
        self.assertEqual(struct.unpack_from("<I", new, 4)[0], len(new))
        self.assertLess(new.index(b"RADIO_NIGHT_FM"), new.index(b"code"), "in front of the code that looks for it")
        numbers = [struct.unpack_from("<H", new, a)[0] for number, _, a, b in icon.tags(new) if number in (1009, 22, 39)]
        self.assertEqual(len(numbers), len(set(numbers)))
        self.assertEqual(icon.added(new, "RADIO_NIGHT_FM", "forge_radio_night_fm"), new, "a second time changes nothing")
        self.assertEqual(icon.without(new, "RADIO_NIGHT_FM"), old)
        self.assertEqual(icon.without(new, "RADIO_01_A"), new, "pictures of the game stay")

    def test_refusals(self):
        old = display("RADIO_01_A")
        for data, station, word in ((old, "RADIO_01_A", "picture of the game"), (display(), "RADIO_X", "no station picture"), (b"CFX\x08" + old[4:], "RADIO_X", "packed"), (old[:-20], "RADIO_X", "cut off")):
            with self.subTest(word), self.assertRaisesRegex(ForgeError, word):
                icon.added(data, station, "forge_radio_x")

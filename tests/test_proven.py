"""proven: what a run of the golden samples writes down, and the line that asset commands carry because of it."""
import base64
import json
import os
import unittest
from unittest import mock

from support import Temp, run

from fivemforge import proven
from fivemforge.registry import COMMANDS, load

JPG = base64.b64decode("/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////2wBDAf/////////////"
                       "/////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAX/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QA"
                       "FQEBAQAAAAAAAAAAAAAAAAAAAAH/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCdABmX/9k=")


def step(kind: str, name: str, what: str, ok: bool = True) -> dict:
    return {"kind": kind, "name": name, "step": what, "ok": ok}


GOLD = {"resource": "gold", "game": "gta5", "build": 3889, "at": "2030-01-02T10:00:00", "measured": True, "finished": True, "about": {"what": "golden", "forge": "2.0.0", "edition": "legacy"},
        "pictures": [{"file": "pictures/01_car_gold_car.jpg", "kind": "car", "name": "gold_car"}],
        "steps": [step("car", "gold_car", "spawns"), step("car", "gold_car", "tuning parts of type 0"), step("car", "gold_car", "person: right?"),
                  step("interior", "gold_open", "walked through the door"), step("interior", "gold_room", "rooms", False),
                  step("sound", "slow", "plays"), step("sound", "bell", "plays", False), step("radio", "RADIO_X", "the station plays")]}


class Proven(Temp):
    def setUp(self):
        super().setUp()
        (self.dir / "home").mkdir()
        patch = mock.patch.dict(os.environ, {"FIVEM_FORGE_HOME": str(self.dir / "home")})
        patch.start()
        self.addCleanup(patch.stop)

    def result(self, **more):
        picture = self.dir / "gold" / "pictures" / "01_car_gold_car.jpg"
        picture.parent.mkdir(parents=True, exist_ok=True)
        picture.write_bytes(JPG)
        return self.write("gold/result.json", json.dumps({**GOLD, **more}))

    def test_a_run_is_remembered_and_said(self):
        self.assertIn("not proven", proven.line("vehicle", "new", {"resource": "x"}))
        d = run("probe", "read", self.result(), code=1)
        self.assertEqual(d["golden"]["proven"], ["car", "parts", "radio", "seamless", "siren"])
        self.assertIn("instanced", d["golden"]["not_proven"])
        said = proven.line("vehicle", "new", {"resource": "x"})
        for word in ("2030-01-02", "3889", "2.0.0", "a person looked"):
            self.assertIn(word, said)
        self.assertIn("nobody looked", proven.line("audio", "radio", {"resource": "x"}))
        self.assertIn("not proven", proven.line("map", "place", {"resource": "x"}))
        shown = run("probe", "proven", code=0)
        self.assertIn("car", shown["legacy"]["proven_in_the_game"])
        self.assertEqual(shown["enhanced"]["proven_in_the_game"], {})

    def test_what_proves_nothing(self):
        for more in ({"about": None}, {"measured": False}, {"steps": [], "during": None}):
            with self.subTest(more):
                self.assertEqual(proven.judged({**GOLD, **more}), {})
        self.assertNotIn("radio", proven.judged({**GOLD, "during": {"kind": "radio", "name": "RADIO_X"}}))

    def test_a_page_with_the_pictures(self):
        out = self.dir / "report"
        d = run("probe", "read", self.result(), "--out", out, code=1)
        text = (out / "report.html").read_text(encoding="utf-8")
        self.assertTrue(d["page"].endswith("report.html"))
        self.assertIn('src="01_car_gold_car.jpg"', text)
        self.assertEqual((out / "01_car_gold_car.jpg").read_bytes(), JPG)
        self.assertIn("walked through the door", text)
        run("probe", "read", self.dir / "gold" / "result.json", "--out", out, code=1)           # its own page is written again
        self.write("mine/report.html", "mine")
        self.assertIn("--force", run("probe", "read", self.dir / "gold" / "result.json", "--out", self.dir / "mine", code=2)["fix"])

    def test_every_command_and_action_exists(self):
        load()
        for kind, (_, by) in proven.KINDS.items():
            for command, actions in by.items():
                with self.subTest(f"{kind} {command}"):
                    self.assertIn(command, COMMANDS)
                    self.assertEqual(set(actions.split()) - set(COMMANDS[command].actions), set())

    def test_the_line_stands_in_an_answer(self):
        d = run("weapon", "new", "WEAPON_ABC", "--like", "pistol", "--name", "abc", "--out", self.dir, code=0)
        self.assertIn("not proven in the game yet", d["proof"])
        self.assertLess(len(d["proof"]), 200)
        self.assertNotIn("proof", run("weapon", "check", self.dir / "abc", code=0))


if __name__ == "__main__":
    unittest.main()

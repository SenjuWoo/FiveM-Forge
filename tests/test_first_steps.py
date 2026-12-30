"""What small models and beginners type first, and where they went wrong: every line here was typed by one."""
import unittest

from support import Temp, run


class FirstSteps(Temp):
    def test_words_that_are_no_command_lead_on(self):
        for typed, wanted in ((("code", "check", "lottery"), "fivemforge check lottery"), (("vehicle-new", "sultan"), "fivemforge plan --route vehicle-new sultan"),
                              (("capabilities", "phone"), "fivemforge plan phone"), (("capabilities", "radio"), "fivemforge capabilities audio radio"),
                              (("server", "migrate", "--help"), "fivemforge capabilities migrate")):
            with self.subTest(" ".join(typed)):
                self.assertEqual(wanted, run(*typed, code=2)["next"])

    def test_help_behind_what_is_made(self):
        self.assertIn("snake", str(run("new", "phone-game", "--help", code=0)["options"]))
        self.assertEqual("phone-app", run("add", "phone-app", "--help", code=0)["recipe"])

    def test_a_guide_by_the_first_word_of_its_name(self):
        self.assertEqual("phone-apps", run("guide", "phone", code=0)["topic"])

    def test_a_car_of_its_own_out_of_a_car_of_the_game(self):
        for wish in ("make a drift version of the sultan as a car of its own", "own spawn name for my car"):
            with self.subTest(wish):
                self.assertEqual("vehicle-new", run("plan", wish, code=0)["route"])

    def test_the_line_for_an_insert_is_one(self):
        res = self.resource("lottery", {"server.lua": "RegisterNetEvent('lottery:buy', function(name)\n    exports.oxmysql:insert('INSERT INTO lottery (name) VALUES (\"' .. name .. '\")')\nend)\n"},
                            "dependency 'oxmysql'")
        found = [f for f in run("check", res, "--full", code=1)["findings"] if f["rule"] == "CLIENT-SQL"]
        self.assertEqual(1, len(found))
        self.assertIn("INSERT INTO", found[0]["fix"])


if __name__ == "__main__":
    unittest.main()

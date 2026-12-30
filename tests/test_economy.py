"""economy: prices and pay read from the files of a server, and a design played for months."""
import json
import unittest

from support import Temp, needs, run

from fivemforge.economy import simulate

JOBS = """
return {
    police = { label = 'Police', grades = { ['0'] = { name = 'Cadet', payment = 100 }, ['1'] = { name = 'Officer', payment = 80 }, ['2'] = { name = 'Chief', payment = 300 } } },
    taxi = { label = 'Taxi', grades = { ['0'] = { name = 'Driver', payment = 50 } } },
    baker = { label = 'Baker', grades = { ['0'] = { name = 'Baker', payment = 50 } } },
    lord = { label = 'Lord', grades = { ['0'] = { name = 'Lord', payment = 5000 } } },
}
"""
CARS = "return {\n" + "\n".join(f"    {m} = {{ model = '{m}', name = '{m}', price = {p}, category = 'compacts' }}," for m, p in
                                (("blista", 6500), ("issi2", 7000), ("panto", 5500), ("prairie", 8000), ("brioso", 900000))) + "\n}\n"
CONFIG = """
Config = {}
Config.PaycheckInterval = 5 * 2 * 60000
Config.StartingMoney = { cash = 500, bank = 2000, crypto = 10 }
Config.Shop = { items = { { name = 'bread', price = 5 }, { name = 'phone', price = 400 }, { name = 'ring', price = 0 } } }
Config.PawnShop = { { name = 'phone', price = 450 }, { name = 'bread', price = 2 } }
Config.Heist = { Reward = 90000 }
"""
SERVER = """
RegisterNetEvent('heist:done', function()
    local player = exports.qbx_core:GetPlayer(source)
    player.Functions.AddMoney('cash', Config.Heist.Reward)
    player.Functions.RemoveMoney('bank', math.random(200, 300))
end)
"""
SEED = """INSERT INTO `job_grades` (`id`, `job_name`, `grade`, `name`, `label`, `salary`, `skin_male`) VALUES
 (1, 'miner', 0, 'new', 'New, one', 70, '{}'),
 (2, 'miner', 1, 'old', 'Old', 140, '{}');
INSERT INTO `vehicles` (`name`, `model`, `price`, `category`) VALUES ('Blista', 'blista', 8000, 'compacts');
"""


class Economy(Temp):
    def server(self):
        self.write("server.cfg", 'sv_hostname "test"\n')
        self.resource("resources/core", {"shared/jobs.lua": JOBS, "shared/vehicles.lua": CARS, "config.lua": CONFIG, "server.lua": SERVER},
                      "shared_scripts {'config.lua', 'shared/*.lua'}\nserver_script 'server.lua'\n")
        return self.dir

    def test_a_server_is_read(self):
        got = run("economy", self.server(), "--full", code=0)
        self.assertEqual({"cash": 500, "bank": 2000}, got["start_money"])
        self.assertEqual(10, got["paycheck"]["minutes"])
        pay = {j["job"]: (j["lowest"], j["highest"]) for j in got["pay_per_hour"]}
        self.assertEqual(((480, 1800), (300, 300)), (pay["police"], pay["taxi"]))
        self.assertEqual(720, got["middle_job_per_hour"])                       # between 300, 300, 1140 and 30000
        self.assertEqual({"name": "panto", "price": 5500, "hours": 4.2}, got["hours_until"][0])
        odd = {o["what"]: o for o in got["does_not_fit"]}
        self.assertIn("phone costs 400 and is taken back for 450", odd["endless money"]["found"])
        self.assertIn("rank 1 gets 80", odd["a higher rank earns less"]["found"])
        self.assertIn("lord", odd["a job far above the others"]["found"])
        self.assertIn("brioso costs 900,000", odd["a price far from its class"]["found"])
        self.assertIn("ring", odd["for free"]["found"])
        self.assertIn("90,000", odd["one payout as big as days of work"]["found"])
        self.assertEqual(2, got["found"]["payouts_in_code"])

    def test_the_page_and_a_design_to_go_on_with(self):
        out = self.dir / "page"
        got = run("economy", self.server(), "--out", out, code=0)
        text = (out / "economy.html").read_text(encoding="utf-8")
        for word in ("police", "phone costs 400", "every car", "<svg"):
            self.assertIn(word, text)
        design = json.loads((out / "design.json").read_text(encoding="utf-8"))
        self.assertEqual((2500, 4), (design["start_money"], len(design["incomes"])))
        run("economy", got["design"], "--out", out / "played", code=0)
        run("economy", self.dir, "--out", out, code=0)                          # its own files again
        (self.dir / "mine").mkdir()
        (self.dir / "mine/economy.html").write_text("my page", encoding="utf-8")
        self.assertIn("--force", run("economy", self.dir, "--out", self.dir / "mine", code=2)["fix"])

    def test_esx_keeps_its_numbers_in_sql(self):
        self.resource("core/es_extended", {"config.lua": "Config.PaycheckInterval = 7 * 60000\n"}, "shared_script 'config.lua'\n")
        self.write("sql/seed.sql", SEED)
        got = run("economy", self.dir, code=0)
        self.assertEqual([{"job": "miner", "lowest": 600, "highest": 1200}], got["pay_per_hour"])
        self.assertEqual(8000, got["hours_until"][0]["price"])

    def test_wrong_calls_say_what_is_right(self):
        design = self.dir / "my.json"
        made = run("economy", "new", design, code=0)
        self.assertEqual(simulate.EXAMPLE, json.loads(design.read_text(encoding="utf-8")))
        self.assertIn("my.json", made["next"])
        run("economy", "new", design, code=2)
        for change, word in (({"incomes": []}, "incomes"), ({"players": "many"}, "players"), ({"players": float("nan")}, "players"), ({"sinks": [{"name": "x", "tax": 3}]}, "tax"),
                             ({"goals": [{"name": "car"}]}, "price"), ({"incomes": [{"name": "job", "per_hour": -5}]}, "per_hour")):
            design.write_text(json.dumps({**simulate.EXAMPLE, **change}), encoding="utf-8")
            self.assertIn(word, run("economy", design, code=2)["error"])
        design.write_text("{", encoding="utf-8")
        self.assertIn("JSON", run("economy", design, code=2)["error"])
        self.assertIn("economy new", run("economy", self.dir / "none.json", code=2)["next"])
        self.assertIn("design", run("economy", self.server(), "--days", 5, code=2)["error"])


class Design(unittest.TestCase):
    def test_the_books_are_right_and_a_seed_repeats(self):
        r = simulate.play(simulate.EXAMPLE, 3)
        self.assertEqual(r, simulate.play(simulate.EXAMPLE, 3))
        self.assertNotEqual(r["days"], simulate.play(simulate.EXAMPLE, 4)["days"])
        made, spent = sum(r["made"].values()), sum(r["destroyed"].values())
        self.assertAlmostEqual(made - spent - r["left_with"], r["days"][-1]["money"], delta=10)
        hours = [g["hours"] for g in r["goals"] if g["hours"] is not None]
        self.assertEqual(sorted(hours), hours)

    def test_costs_change_the_verdict(self):
        def words(**change):
            return " ".join(simulate.verdict(simulate.play({**simulate.EXAMPLE, **change}))["in_words"])
        self.assertIn("piles up", words(sinks=[], goals=[]))
        self.assertIn("runs dry", words(sinks=[{"name": "rent", "per_day": 20000}], goals=[]))
        self.assertIn("nobody reached", words(goals=[{"name": "moon", "price": 10 ** 11}]))
        one = simulate.play({"incomes": [{"name": "a", "per_hour": 10}], "players": 1, "leaving_percent_per_day": 50, "days": 30})
        self.assertGreaterEqual(min(d["players"] for d in one["days"]), 1)


@needs("browser", "texconv")
class Pictures(Temp):
    def test_a_page_as_a_picture(self):
        from fivemforge import sheet
        from fivemforge.clothing import images
        text = sheet.page("T", "s", [sheet.lines("L", "n", "day", [1, 2], [("a", [1, 5]), ("b", [2, 2])]), sheet.bars("B", "n", [("x", 0, 5, "5")])])
        img = images.load(sheet.picture(text, self.dir, self.dir / "p.png", 700))
        self.assertEqual(700, img.width)
        self.assertGreater(img.height, 400)


if __name__ == "__main__":
    unittest.main()

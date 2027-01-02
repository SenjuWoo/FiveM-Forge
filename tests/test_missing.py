"""A new thing is compared with the others of its kind: where they all stand and it does not, it was forgotten."""
import unittest
from unittest import mock

from support import Temp, run

CARS = ["sultan", "adder", "zentorno", "blista", "kuruma"]


class Missing(Temp):
    def setUp(self):
        super().setUp()
        self.res = self.dir / "server/resources"
        self.write("core/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        self.write("core/shared/vehicles.lua", "return {\n" + "".join(f"  {{ model = '{c}', category = 'sports', price = 1 }},\n" for c in [*CARS, "mycar"]) + "}\n")
        self.write("core/shared/items.lua", "return {\n" + "".join(f"  ['{c}'] = {{ label = '{c}', weight = 1 }},\n" for c in ("bread", "water", "phone", "pick")) + "}\n")
        self.write("staff/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        self.write("staff/web/cars.js", "cars([\n" + "".join(f'["{c}","Name"],\n' for c in CARS) + "])\n")
        self.write("staff/robbery.lua", "Cars = { 'adder', 'sultan', 'blista' }\n")
        self.write("staff/tests/cars_spec.lua", "x = { 'adder', 'sultan', 'blista', 'kuruma', 'zentorno' }\n")
        for c in CARS:
            self.write(f"phone/web/cars/{c}.webp", "x")
        self.write("phone/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\n")
        for c in ("bread", "water", "phone", "pick"):
            self.write(f"phone/web/items/{c}.png", "x")

    def write(self, name, text):
        p = self.res / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, "utf-8")

    def ask(self, name, *more, code=0):
        return run("missing", name, self.res.parent, *more, code=code)

    def test_a_forgotten_car(self):
        d = self.ask("mycar", code=1)
        self.assertEqual({"resources/staff/web/cars.js", "resources/phone/web/cars/mycar.webp"}, {r["place"] for r in d["missing"]}, d)
        listed = next(r for r in d["missing"] if r["place"].endswith(".js"))
        self.assertEqual(("5 of 5 vehicles", 'line 2: ["sultan","Name"],'), (listed["has"], listed["like"]))
        self.assertEqual(["resources/core/shared/vehicles.lua"], d["there"])
        self.assertNotIn("_spec", str(d))

    def test_complete(self):
        self.write("phone/web/cars/mycar.webp", "x")
        self.write("staff/web/cars.js", str([*CARS, "mycar"]))
        self.assertNotIn("missing", self.ask("mycar"))
        (self.res / "phone/web/items/bread.png").unlink()
        self.write("phone/web/items/Bread.png", "x")
        self.assertEqual("items", self.ask("pick")["kind"], "one picture in capitals says nothing")

    def test_one_no_list_knows_yet(self):
        self.assertIn("--kind", self.ask("newcar", code=2)["fix"])
        self.assertIn("resources/core/shared/vehicles.lua", [r["place"] for r in self.ask("newcar", "--kind", "vehicles", code=1)["missing"]])
        self.assertIn("--like", self.ask("police", "--kind", "jobs", code=2)["fix"])
        d = self.ask("tea", "--like", "bread,water,pick", code=1)
        self.assertEqual({"resources/core/shared/items.lua", "resources/phone/web/items/tea.png"}, {r["place"] for r in d["missing"]}, d)
        self.assertIn("three", self.ask("tea", "--like", "bread", code=2)["error"])
        self.assertIn("in no file", self.ask("tea", "--like", "braed,watr,pcik", code=2)["error"], "nothing compared is no ok")
        self.write("staff/homes.lua", "Homes = { 'Grove Street 1', 'Grove Street 2', 'Grove Street 3' }\n")
        d = self.ask("Grove Street 4", "--like", "Grove Street 1,Grove Street 2,Grove Street 3", code=1)
        self.assertEqual(["resources/staff/homes.lua"], [r["place"] for r in d["missing"]])
        self.assertIn('missing "grove street 4"', d["next"])
        self.write("staff/homes.lua", "Homes = { 'Grove Street 1', 'Grove Street 2', 'Grove Street 3', 'Grove Street 40' }\n")
        self.ask("Grove Street 4", "--like", "Grove Street 1,Grove Street 2,Grove Street 3", code=1)
        self.write("staff/homes.lua", "Homes = { 'Grove Street 1', 'Grove Street 2', 'Grove Street 3', 'Grove Street 4' }\n")
        self.ask("Grove Street 4", "--like", "Grove Street 1,Grove Street 2,Grove Street 3", code=0)

    def test_a_resource_with_cars_and_lists(self):
        meta = "<CVehicleModelInfo__InitDataList><InitDatas>%s</InitDatas></CVehicleModelInfo__InitDataList>"
        cars = "".join(f"<Item><modelName>{c}</modelName></Item>" for c in ("m5", "m5police"))
        self.write("m5/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nfiles { 'vehicles.meta' }\ndata_file 'VEHICLE_METADATA_FILE' 'vehicles.meta'\n")
        self.write("m5/vehicles.meta", meta % cars)
        self.write("m5/list.lua", str(CARS).replace("[", "return {").replace("]", "}"))
        self.assertIn("resources/m5/list.lua", [r["place"] for r in self.ask("mycar", code=1)["missing"]], "a list beside a car counts, too")
        self.assertEqual("m5", self.ask("m5", code=1)["name"], "the car that is called like its resource")

    def test_weapons(self):
        guns = ["WEAPON_PISTOL", "WEAPON_KNIFE", "WEAPON_BAT", "WEAPON_NEW"]
        row = "  ['%s'] = { label = 'x', weight = 1 },\n"
        self.write("core/shared/weapons.lua", "return {\n" + "".join(row % g for g in guns) + "}\n")
        for g in guns[:3]:
            self.write(f"phone/web/guns/{g}.png", "x")
        d = self.ask("weapon_new", code=1)
        self.assertEqual(("weapons", ["resources/phone/web/guns/WEAPON_NEW.png"]), (d["kind"], [r["place"] for r in d["missing"]]), d)
        self.write("phone/web/guns/weapon_new.png", "x")
        self.assertIn("WEAPON_NEW.png", str(self.ask("weapon_new", code=1)["missing"]), "written as the others")

    def test_some_of_them_are_a_choice(self):
        self.write("core/shared/vehicles.lua", "return {\n" + "".join(f"  {{ model = '{c}', price = 1 }},\n" for c in [*CARS, *(f"other{i}" for i in range(20)), "mycar"]) + "}\n")
        self.write("staff/robbery.lua", "Cars = { 'adder', 'sultan', 'blista', 'kuruma', 'zentorno' }\n")
        self.write("staff/words.lua", "-- adder sultan blista kuruma zentorno\n")
        d = self.ask("mycar")
        self.assertEqual({"resources/staff/robbery.lua", "resources/staff/web/cars.js"}, {r["place"] for r in d["decide"]}, d)

    def test_plan_never_names_a_test_server(self):
        from fivemforge.route import answer
        from fivemforge.server import devcopy

        server, u = self.res.parent, {"framework": [], "names": {}}
        with mock.patch.object(answer, "config", return_value={"server": str(server)}), mock.patch.object(answer.names, "fill", lambda text, _: text):
            self.assertNotIn("<server>", answer._fill("missing x <server>", u))
            (server / devcopy.MADE).write_text("x")
            self.assertIn("<server>", answer._fill("missing x <server>", u))
            self.write("[mine]/a/fxmanifest.lua", "")
            with mock.patch.object(answer.Path, "cwd", return_value=self.res / "[mine]/a"):
                self.assertEqual(str(self.res.resolve()), answer._here(), "a resources folder alone")
                (self.res.parent / "server.cfg").write_text("")
                self.assertEqual(str(self.res.parent.resolve()), answer._here(), "the server above it goes first")

    def test_plan_leads_there_and_builds_no_second_menu(self):
        d = run("plan", "add my new car to the server so it is in the car dealer, the admin menu and the garage app with a picture", code=0)
        self.assertEqual("add-shop-vehicle", d["route"])
        self.assertIn("fivemforge missing", str(d["steps"]))
        self.assertNotIn("also_needs", d)
        self.assertEqual(2, len(d["also_there"]["for"]), d)
        for wish, route in (("the crafting recipe for it", "module-crafting"), ("the farm where players grow it", "module-farming")):
            d = run("plan", f"add a new item and {wish}", code=0)
            self.assertIn(route, str(d), "has to be made")
            self.assertNotIn("also_there", d)
        self.assertNotIn("also_there", run("plan", "add a new car and my new admin menu", code=0))
        for wish in ("add my new car so it is in the admin menu", "the car i added is missing from the garage app", "add a new car and our own admin menu"):
            self.assertEqual("everywhere", run("plan", wish, code=0)["route"], wish)
        self.assertEqual("module-admin-panel", run("plan", "make an admin menu", code=0)["route"])
        d = run("plan", "add a police job and an admin menu", code=0)
        self.assertIn("module-admin-panel", str(d), "a wish for a new one stays one")


if __name__ == "__main__":
    unittest.main()

"""Cars somebody owns: properties and tables between frameworks, `add owned-vehicle`, and the shop rules."""
import json
import re
import unittest

from support import FIXTURES, ROOT, Temp, needs, run

from fivemforge.vehicles import props as vp

FW = ROOT / ".forge" / "frameworks"
SULTAN = 970598228

# What players do to a car, as changes to the car of fixtures/ownership/car.lua.
CARS = {
    "plain": "",
    "tuned": "Car.mods = { [0] = 2, [11] = 3, [12] = 2, [14] = 30, [16] = 4, [23] = 11, [24] = 11, [46] = 2, [47] = 0, [49] = 1 } "
             "Car.toggles = { [18] = true, [20] = true, [22] = true } Car.variation = { [23] = true, [24] = true } "
             "Car.neon = { true, false, true, true } Car.neonColour = { 10, 20, 30 } Car.smoke = { 1, 2, 3 } "
              "Car.numbers.WindowTint = 2 Car.numbers.InteriorColor = 5 Car.numbers.DashboardColor = 7 "
             "Car.colours = { 12, 0 } Car.extra = { 4, 8 } Car.plate = 'ABC 123 '",
    "painted": "Car.custom1 = { 200, 10, 10 } Car.custom2 = { 0, 0, 5 } Car.paint = { 3, 4 } Car.livery = 3 Car.roofLivery = 1 Car.extras[1] = false "
               "Car.extras[10] = false Car.xenon = { 9, 8, 7 }",
    "wrap": "Car.mods = { [48] = 6 } Car.toggles = { [17] = true, [19] = true, [21] = true }",
    "wreck": "Car.burst = { [0] = 1, [4] = 2 } Car.windows = { [0] = true, [3] = true } Car.doors = { [1] = true, [4] = true } "
             "Car.numbers.BodyHealth = 412.0 Car.canBurst = false Car.drift = true Car.wheelHealth[1] = 350.0 Car.numbers.FuelLevel = 31.0",
    "three_wheels": "Car.burst = { [1] = 2 } Car.off = { [1] = true }",
}
# what only some of the formats hold
ONLY = {"paint": {"ox", "esx"}, "canBurst": {"ox", "esx"}, "drift": {"ox", "esx"}, "wheels": {"esx", "qbcore"}, "off": {"ox", "esx"},
        "xenon": {"esx", "qbcore"}}


def row(plate, stored=1, owner="char1:aa", pound=None, **props):
    """One row of ESX's owned_vehicles, as phpMyAdmin exports it: numbers are texts."""
    car = {"model": SULTAN, "plate": plate, "extras": {"10": True, "12": False}, "modLivery": -1, "modEngine": 3, "color1": 12, "color2": 5,
           "tyreBurst": {"0": True, "1": False}, "fuelLevel": 41.5, "engineHealth": 612.5, "bodyHealth": 1000.0, **props}
    return {"owner": owner, "plate": plate, "vehicle": json.dumps(car), "type": "car", "job": None, "stored": str(stored),
            "parking": "SanAndreasAvenue" if stored and not pound else None, "pound": pound}


class Properties(Temp):
    def client(self, lua: str) -> dict:
        """Lua next to the frameworks' own get and set functions, on the car of the fixture. Returns what it prints as RESULT name json."""
        qb = (FW / "qbcore/qb-core/client/functions.lua").read_text(encoding="utf-8")
        at = qb.index("function QBCore.Functions.GetVehicleProperties")
        end = qb.index("\nend\n", qb.index("function QBCore.Functions.SetVehicleProperties")) + 5
        ox = (FW / "libs/ox_lib/resource/vehicleProperties/client.lua").read_text(encoding="utf-8")
        self.resource("cars", {
            "client_1.lua": (FIXTURES / "ownership/car.lua").read_text(encoding="utf-8"),
            "client_2.lua": ox[ox.index("local gameBuild ="):],
            "client_3.lua": (FW / "esx/esx_core/[core]/esx_lib/imports/game/client.lua").read_text(encoding="utf-8"),
            "client_4.lua": qb[at:end],
            "client_5.lua": "local get = { ox = lib.getVehicleProperties, esx = xLib.game.getVehicleProperties, "
                             "qbcore = QBCore.Functions.GetVehicleProperties }\n"
                            "local set = { ox = lib.setVehicleProperties, esx = xLib.game.setVehicleProperties, "
                             "qbcore = QBCore.Functions.SetVehicleProperties }\n" + lua})
        r = run("boot", self.dir / "cars", "--full", "--log", 5000, "--seconds", 1, code=0)
        return {m[1]: json.loads(m[2]) for m in (re.search(r"RESULT (\S+)\s+(\{.*)", line) for line in r["log"]) if m}

    @needs("sim", "libs", "qbcore", "esx")
    def test_the_genuine_functions_dress_the_same_car(self):
        """Saved by one framework, converted, put on by another: the car looks as before."""
        saved = self.client("".join(
            f"Car = NewCar({SULTAN}, {str(name == 'painted').lower()}) {change} print('RESULT {name}', json.encode(Describe()))\n"
            f"for format, read in pairs(get) do print('RESULT {name}/' .. format, json.encode(read(1))) end\n" for name, change in CARS.items()))
        self.assertEqual(len(saved), len(CARS) * 4)
        lua, lost = "", {}
        for name in CARS:
            for old in vp.TELLING:
                self.assertEqual(vp.detect(saved[f"{name}/{old}"]), old)
                for new in vp.TELLING.keys() - {old}:
                    out, lost[name, old, new] = vp.convert(saved[f"{name}/{old}"], old, new)
                    self.assertEqual(vp.detect(out), new)
                    lua += (f"Car = NewCar({SULTAN}, {str(name == 'painted').lower()}) set.{new}(1, json.decode([==[{json.dumps(out)}]==])) "
                            f"print('RESULT {name}/{old}/{new}', json.encode(Describe()))\n")
        worn = self.client(lua)
        self.assertEqual(len(worn), len(lost))
        for (name, old, new) in lost:
            for field, before in saved[name].items():
                if {old, new} <= ONLY.get(field, {old, new}):
                    with self.subTest(car=name, saved_by=old, put_on_by=new, field=field):
                        self.assertEqual(worn[f"{name}/{old}/{new}"][field], before)
        self.assertEqual(lost["wreck", "esx", "qbcore"].keys(), {"tyresCanBurst", "driftTyres"})
        self.assertEqual(lost["wreck", "esx", "ox"].keys(), {"wheelHealth"})
        self.assertEqual(lost["three_wheels", "ox", "qbcore"].keys(), {"tyres"})
        self.assertEqual(lost["painted", "ox", "qbcore"].keys(), {"paintType1", "paintType2"})
        self.assertEqual({k: v for k, v in lost.items() if k[0] in ("plain", "tuned", "wrap") and v}, {})

    def test_one_car(self):
        saved = self.write("car.json", '{"model": 970598228, "extras": {"1": true, "2": false}, '
                                       '"modLivery": 3, "modLiveryIndex": 3, "color1": [1, 2, 3]}')
        r = run("convert-props", saved, "--to", "qbox", "--out", self.dir / "new.json", code=0)
        self.assertEqual((r["from"], r["lost"], r["props"]["extras"]), ("ESX", {}, {"1": 0, "2": 1}), "0 means on for ox_lib")
        self.assertEqual(json.loads((self.dir / "new.json").read_text(encoding="utf-8")), r["props"])
        self.assertIn("reads this format", run("convert-props", saved, "--to", "esx", code=2)["error"])
        self.assertIn("not qbcore", run("convert-props", saved, "--to", "ox", "--from", "qbcore", code=2)["error"])
        for text, said in (('{"extras": {"1": 1}}', "nothing here shows which one"), ("{}", "no vehicle properties"),
                           ("[]", "no rows"), ("nonsense", "is not JSON"),
                           ('[{"name": "bread", "count": 2}]', "not the columns"), ('["a"]', "no rows")):
            with self.subTest(text):
                self.assertIn(said, run("convert-props", self.write("bad.json", text), "--to", "ox", code=2)["error"])
        self.assertIn("no such file", run("convert-props", self.dir / "none.json", "--to", "ox", code=2)["error"])
        self.assertIn("SQL dump", run("convert-props", self.write("dump.sql", "INSERT"), "--to", "ox", code=2)["error"])

    def test_a_table_goes_there_and_back(self):
        rows = [row("AAA 111"), row("BBB 222", 0), row("CCC 333", 1, "char1:bb", "LosSantos")]
        first = self.write("owned_vehicles.json", json.dumps([{"type": "header"}, {"type": "table", "name": "owned_vehicles", "data": rows}]))
        for to, new in (("qbcore", "ABC12345"), ("qbox", "ABC12345"), ("ox", 7), ("nd", 7)):
            for kind in (".json", ".csv"):
                with self.subTest(to=to, kind=kind):
                    there = self.dir / f"there{kind}"
                    owners = self.write("owners.json", json.dumps({"char1:aa": new, "char1:bb": "other"}))
                    r = run("convert-props", first, "--to", to, "--garage", "pillbox", "--owners", owners, "--out", there, code=0)
                    self.assertEqual((r["rows"], r["converted"], r["saved_as"], r["lost_in_cars"]), (3, 3, {"ESX": 3}, {}))
                    back = run("convert-props", there, "--to", "esx", "--garage", "SanAndreasAvenue", "--out", self.dir / "back.json", code=0)
                    self.assertEqual(back["converted"], 3)
                    for old, got in zip(rows, json.loads((self.dir / "back.json").read_text(encoding="utf-8"))):
                        self.assertEqual((got["plate"], got["type"], got["parking"]), (old["plate"], "car", old["parking"]))
                        self.assertEqual(int(got["stored"]), 0 if old["pound"] else int(old["stored"]), "no framework but ESX knows which impound")
                        self.assertEqual(vp.read(json.loads(got["vehicle"]), "esx"), vp.read(json.loads(old["vehicle"]), "esx"))

    def test_rows_that_cannot_move(self):
        table = [row("AAA 111"), row("AAA 111"), row("BBB 222", model=12345), row("TOO LONG 9"), {**row("DDD 444"), "vehicle": '{"mod'},
                 row("EEE 555", owner="char1:zz"), row("FFF 666", model=vp.signed32(vp.joaat("mycar")))]
        f = self.write("t.json", json.dumps(table))
        owners = self.write("owners.json", '{"char1:aa": "ABC12345"}')
        r = run("convert-props", f, "--to", "qbox", "--owners", owners, "--models", "Mycar, other", "--out", self.dir / "o.json", code=1)
        self.assertEqual((r["converted"], r["left_out_total"], r["same_plate"]), (3, 4, ["AAA 111"]))
        self.assertEqual([x["row"] for x in r["left_out"]], [3, 4, 5, 6])
        self.assertEqual([x["vehicle"] for x in json.loads((self.dir / "o.json").read_text(encoding="utf-8"))], ["sultan", "sultan", "mycar"])
        with_job = self.write("j.json", json.dumps([{**row("A"), "job": "police"}]))
        self.assertIn("columns_without_a_place", run("convert-props", with_job, "--to", "nd", code=0))
        self.assertIn("rows of owned_vehicles", run("convert-props", f, "--from", "qbox", "--to", "esx", code=2)["error"])
        self.assertIn(".csv", run("convert-props", f, "--to", "qbox", "--out", self.dir / "o.txt", code=2)["error"])
        added = ("<CVehicleModelInfo__InitDataList><InitDatas><Item><modelName>mycar</modelName>"
                 "<type>VEHICLE_TYPE_CAR</type></Item></InitDatas></CVehicleModelInfo__InitDataList>")
        self.resource("cars/mycar", {"vehicles.meta": added}, "files { 'vehicles.meta' } data_file 'VEHICLE_METADATA_FILE' 'vehicles.meta'")
        r = run("convert-props", self.write("m.json", json.dumps([table[-1]])), "--to", "ox", "--server", self.dir / "cars", "--garage", "a", code=0)
        self.assertEqual(r["first_row"]["model"], "mycar")

    def test_player_vehicles_of_a_server_that_moved_from_qbcore(self):
        """Qbox uses the table of QBCore; cars saved before the move still have QBCore's format."""
        base = {"id": 1, "license": "license:x", "citizenid": "ABC12345", "vehicle": "sultan", "hash": str(SULTAN), "garage": "pillbox", "fuel": 90,
                "engine": 1000, "body": 1000, "state": 1}
        rows = [{**base, "plate": "OLD1", "mods": json.dumps({"model": SULTAN, "plate": "OLD1", "extras": {"1": True},
                                                            "modFrontWheels": 1, "tireBurstState": {}})},
                {**base, "plate": "NEW1", "mods": json.dumps({"model": SULTAN, "plate": "NEW1", "extras": {"1": 0},
                                                            "modRoofLivery": 1, "tyres": []})},
                {**base, "plate": "BARE", "mods": "{}"}]
        f = self.write("player_vehicles.json", json.dumps(rows))
        r = run("convert-props", f, "--to", "qbox", "--out", self.dir / "out.json", code=0)
        self.assertEqual(r["saved_as"], {"QBCore": 1, "ox_lib (Qbox, ox_core, ND_Core)": 2})
        out = json.loads((self.dir / "out.json").read_text(encoding="utf-8"))
        self.assertEqual([json.loads(x["mods"]).get("extras") for x in out], [{"1": 0}, {"1": 0}, None])
        self.assertEqual({k: v for k, v in out[0].items() if k != "mods"}, {k: v for k, v in rows[0].items() if k != "mods"})
        unclear = self.write("u.json", json.dumps([{**base, "plate": "A", "mods": '{"extras": {"1": 1}}'}]))
        self.assertIn("--from", run("convert-props", unclear, "--to", "qbox", code=1)["left_out"][0]["fix"])

    @needs("sim", "libs", "esx", "qbcore", "qbox", "nd")
    def test_the_other_framework_reads_the_rows(self):
        """Converted rows go into the genuine schema, and the framework's own functions or the garage template show the cars."""
        rows = [row("AAA 111"), row("BBB 222", 0), row("CCC 333", 0, pound="LosSantos")]
        first = self.write("owned_vehicles.json", json.dumps(rows))
        owners = self.write("owners.json", '{"char1:aa": "SOMEBODY"}')
        states = "for _, car in ipairs(p:callback('garage:list', 'motel').list) do states[car.plate] = car.state end"
        props = "expect(cars[1].props.modEngine):is(3) expect(cars[1].props.extras['10']):is(0) expect(cars[1].props.extras['12']):is(1)"
        read = {
            "qbox": f"""local cars = sim:eval('garage', 'return exports.qbx_vehicles:GetPlayerVehicles({{ citizenid = ... }})', p:character())
    expect(cars):count(3) expect(cars[1]):has({{ modelName = 'sultan', garage = 'motel', state = 1 }}) {props} {states}""",
            "nd": """local cars = sim:eval('garage', 'return exports.ND_Core:getVehicles(...)', p:character())
    for _, car in ipairs(cars) do states[car.plate] = car.available and 'garaged' or car.impounded and 'impounded' or 'lost' end
    expect(cars[1].properties.modEngine):is(3)""",
            "qbcore": states, "esx": states}
        for fw, look in read.items():
            with self.subTest(fw):
                path = first
                if fw == "esx":  # there and back, to have rows of another framework
                    run("convert-props", first, "--to", "qbcore", "--garage", "motel", "--out", self.dir / "qb.json", code=0)
                    path = self.dir / "qb.json"
                run("convert-props", path, "--to", fw, "--owners", owners, "--garage", "motel", "--out", self.dir / "out.json", code=0)
                out = json.loads((self.dir / "out.json").read_text(encoding="utf-8"))
                if fw == "nd":
                    self.resource("nd/garage", {"server.lua": "-- the spec runs its code here\n"})
                else:
                    run("new", "garage", "garage", "--set", f"framework={fw}", "--in", self.dir / fw, code=0)
                spec = self.write(f"{fw}/garage/tests/garage_spec.lua", f"""it('knows the cars', function()
    local sim = Sim.new()
    local p, states = sim:join('Ann'):login(), {{}}
    if '{fw}' ~= 'nd' then p:setCoords(sim:eval('garage', 'return Config.Garages.motel.take')) end
    for _, row in ipairs(json.decode([==[{json.dumps(out)}]==])) do
        local names, marks, values = {{}}, {{}}, {{}}
        for name, value in pairs(row) do
            names[#names + 1], marks[#marks + 1], values[#values + 1] = '`' .. name .. '`', '?', value == 'SOMEBODY' and p:character() or value
        end
        sim:sql(('INSERT INTO `{vp.TABLES[fw]}` (%s) VALUES (%s)'):format(table.concat(names, ', '), table.concat(marks, ', ')), values)
    end
    {look}
    expect(states):equals({{ ['AAA 111'] = 'garaged', ['BBB 222'] = 'lost', ['CCC 333'] = '{"lost" if fw == "esx" else "impounded"}' }})
end)
""")
                done = run("test", spec, *(("--framework", "nd") if fw == "nd" else ()))
                self.assertEqual((done["passed"], done["failed"]), (1, 0), done)


class Shops(Temp):
    def spec(self, folder, text, *args):
        done = run("test", self.write(f"{folder}/tests/own_spec.lua", text), *args)
        self.assertEqual((done["passed"], done["failed"]), (text.count("it('"), 0), done)

    @needs("sim", "libs", "esx", "qbcore", "qbox")
    def test_a_bought_car_comes_out_of_the_garage(self):
        for fw in ("qbox", "qbcore", "esx"):
            with self.subTest(fw):
                for kind, name in (("vehicle-shop", "dealer"), ("garage", "garage")):
                    run("new", kind, name, "--set", f"framework={fw}", "--in", self.dir / fw, code=0)
                    for spec in (self.dir / fw / name / "tests").glob("*_spec.lua"):
                        spec.unlink()
                self.write(f"{fw}/dealer/tests/both_spec.lua", """it('is bought, waits, and drives', function()
    local sim = Sim.new({ files = { ['dealer/config/shared.lua'] = function(text) return text .. ' Config.Shops.pdm.delivery = {}' end } })
    local p = sim:join('Ann'):login({ bank = 50000 }):setCoords(sim:eval('dealer', 'return Config.Shops.pdm.counter'))
    expect(p:callback('dealer:buy', 'pdm', 'sultan', 4)):is('bought_garage')
    p:setCoords(sim:eval('garage', 'return Config.Garages.motel.take'))
    local car = p:callback('garage:list', 'motel').list[1]
    expect(car.state):is('garaged')
    expect(p:callback('garage:take', 'motel', car.plate)):is('taken')
    sim:advance(1500)
    expect(p:entity().vehicle.model):is(`sultan`)
    expect(p:entity().vehicle.props.color1):is(27)
end)
""")
                done = run("test", self.dir / fw)
                self.assertEqual((done["passed"], done["failed"]), (1, 0), done)

    @needs("sim", "libs", "ox")
    def test_ox_core_vehicles_in_the_simulator(self):
        """The stand-in for ox_core's TypeScript keeps the rules of its source: rows, registry, impound, unknown models."""
        self.resource("mine", {"server.lua": "function Row() return MySQL.single.await('SELECT * FROM vehicles') end\n"},
                      "server_script '@oxmysql/lib/MySQL.lua'\ndependencies { 'ox_core', 'oxmysql' }")
        self.spec("mine", """local sim, p, car
local function core(name, ...) return sim:eval('mine', 'return exports.ox_core[...](nil, select(2, ...))', name, ...) end
local function row() sim:advance(100) return sim:eval('mine', 'return Row()') end
before_each(function()
    sim = Sim.new()
    p = sim:join('Ann'):login()
    car = core('CreateVehicle', { model = 'sultan', owner = tonumber(p:character()), stored = 'legion', properties = { color1 = 3 } })
end)

it('writes a row and shows no more than the class does', function()
    expect(car.vin):matches('^%dKASU..%d+$')
    expect(car.stored):falsy()
    expect(row().stored):is('legion')
    expect(sim:entities('vehicle')):count(0)
    expect(core('CallVehicle', car.vin, 'getProperties')):equals({ color1 = 3 })
end)

it('brings a stored one out, stores it and deletes it', function()
    local out = core('SpawnVehicle', car.id, vector3(1.0, 2.0, 70.0), 90.0)
    expect(sim:entities('vehicle')):count(1)
    expect(row().stored):falsy()
    expect(core('SpawnVehicle', car.id, vector3(1.0, 2.0, 70.0))):falsy()
    core('CallVehicle', out.vin, 'setStored', 'pier', true)
    expect(sim:entities('vehicle')):count(0)
    expect(row().stored):is('pier')
    core('CallVehicle', out.vin, 'delete')
    expect(row()):falsy()
end)

it('moves the vehicles of a script that stops into the impound', function()
    core('SpawnVehicle', car.id, vector3(1.0, 2.0, 70.0))
    sim:stop('mine')
    expect(sim:entities('vehicle')):count(0)
    sim:advance(100)
    expect(sim:sql('SELECT stored FROM vehicles')[1].stored):is('impound')
end)

it('refuses a model it does not know', function()
    expect(function() core('CreateVehicle', { model = 'notacar' }) end):fails('CreateVehicle')
    expect(sim:errors('model is invalid')):count(1)
end)
""", "--framework", "ox")

    @needs("sim", "libs", "qbox")
    def test_what_the_rules_say_about_ox_inventory(self):
        """SHOP-ANYWHERE, SHOP-NO-PRICE, HOOK-ERROR, HOOK-WAIT and CRAFT-ZERO describe what the genuine inventory does."""
        self.resource("mine", {"server.lua": """local WARES = { { name = 'burger', price = 100 }, { name = 'water' } }
exports.ox_inventory:RegisterShop('Kiosk', { name = 'Kiosk', inventory = WARES, locations = { vec3(10.0, 10.0, 70.0) } })
exports.ox_inventory:RegisterShop('Nowhere', { name = 'Nowhere', inventory = WARES })
exports.ox_inventory:registerHook('buyItem', function(payload)
    if Slow then Wait(200) end
    if Broken then return payload.toSlot.name == 'nothing' end
end)
"""}, "dependencies { 'qbx_core', 'ox_inventory' }")
        self.spec("mine", """local sim, p
local TOOLS <const> = { 'hammer', 'saw', 'drill', 'file', 'pliers', 'vice', 'torch', 'anvil', 'awl', 'clamp', 'chisel', 'wrench', 'ratchet', 'mallet', 'plane', 'rasp' }  -- the order of a table is chance; all of them ordered alike is one run in 65,000
before_each(function()
    local items, recipes = {}, {}
    for i, tool in ipairs(TOOLS) do
        items[i] = tool
        recipes[i] = ("{ name = 'lockpick', ingredients = { %s = 0, scrapmetal = 1 }, duration = 0 }"):format(tool)
    end
    sim = Sim.new({ items = items, files = { ['ox_inventory/data/crafting.lua'] = function()
        return ("return { { name = 'bench', items = { %s } } }"):format(table.concat(recipes, ', '))
    end } })
    p = sim:join('Ann'):login({ cash = 100, items = { scrapmetal = 20 } }):setCoords(vec3(10.0, 10.0, 70.0))
    sim:advance(1000)
end)
local function buy(times, slot)
    p:flood(times, 'ox_inventory:buyItem', { toType = 'player', count = 1, fromSlot = slot or 1, toSlot = 20 })
    sim:advance(1000)
end

it('sells one for the money of one', function()
    p:callback('ox_inventory:openShop', { type = 'Kiosk', id = 1 })
    buy(2)
    expect(p:items('burger')):is(1)
end)

it('sells two for the money of one while a hook waits', function()
    sim:eval('mine', 'Slow = true')
    p:callback('ox_inventory:openShop', { type = 'Kiosk', id = 1 })
    buy(2)
    expect(p:items('burger')):is(2)
    expect(p:items('money')):is(0)
end)

it('sells although the hook fails', function()
    sim:eval('mine', 'Broken = true')
    p:callback('ox_inventory:openShop', { type = 'Kiosk', id = 1 })
    buy(1)
    expect(p:items('burger')):is(1)
    expect(sim:errors('attempt to index a number value')):count(1)
end)

it('sells from afar and for nothing', function()
    p:setCoords(vec3(3000.0, 10.0, 70.0))
    p:callback('ox_inventory:openShop', { type = 'Kiosk', id = 1 })
    buy(1, 2)
    expect(p:items('water')):is(0)
    p:callback('ox_inventory:openShop', { type = 'Nowhere' })
    buy(1, 2)
    expect(p:items('water')):is(1)
    expect(p:items('money')):is(100)
end)

it('forgets ingredients after a 0', function()
    for i, tool in ipairs(TOOLS) do
        p:give(tool)
        p:flood(1, 'ox_inventory:craftItem', 'bench', 1, i, 20 + i)
        sim:advance(1000)
    end
    expect(p:items('lockpick')):is(#TOOLS)
    expect(p:items('scrapmetal') > 20 - #TOOLS):truthy()
end)
""")

    def test_messages_lead_to_one_answer(self):
        for text, guide in {
            "a vehicle with this plate already exists in the player_vehicles table": "ownership",
            "a createPlayerVehicle event hook cancelled this operation": "ownership",
            'Execution of event hook "licences:3" took 212.31ms.': "shops",
            'Event hook "licences:3" has rejected the action.': "shops",
            "AddHook: Invalid hook type buyItem": "shops",
            "Inventory tried to open an invalid identifier": "shops",
            "AddItem: Not enough weight available": "shops",
            "Unsupported field type 9 in AdvancedData during SET_VEHICLE_HANDLING_FIELD.": "handling",
            "no entity for vehicle 1234 in SET_VEHICLE_HANDLING_FLOAT": "handling",
        }.items():
            with self.subTest(text):
                got = run("explain", text, code=0)
                self.assertEqual((got["matches"], got["items"][0]["guide"].split("#")[0]), (1, guide), got)


if __name__ == "__main__":
    unittest.main()

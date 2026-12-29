"""add: edits on copies of the genuine framework files, then the frameworks start and are asked for the new entry."""
import shutil
import struct
import unittest
import zlib

from support import FRAMEWORKS, Temp, needs, run
from fivemforge import content

FW = FRAMEWORKS


def png(path, w, h):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(b"\0" * (w + 1) * h)) + chunk(b"IEND", b""))


class Add(Temp):
    def server(self, *resources):
        for r in resources:
            shutil.copytree(FW / r, self.dir / "resources" / r.split("/")[-1])

    def add(self, *args, code=0):
        return run("add", *args[:2], "--server", self.dir, *args[2:], code=code)

    def said(self, depends, lua, framework):
        """Boot everything with one more resource that prints what it finds."""
        self.resource("resources/zz_probe", {"server.lua": f"CreateThread(function() Wait(1500) {lua} end)\n"}, f"dependencies {{ {depends} }}")
        r = run("boot", self.dir / "resources", "--framework", framework, "--players", 0, "--seconds", 4)
        self.assertEqual(r.get("errors", []), [])
        return "\n".join(str(x) for x in r["log"])

    def test_items_of_a_script_for_others(self):
        """No server: the files a stranger needs for each inventory, inside the resource."""
        res = self.resource("fishing", {"server.lua": "print(1)"})
        png(self.dir / "bass.png", 128, 128)
        dry = run("add", "item", "bass", "--for", res, "--weight", 900, "--dry-run", code=0)
        self.assertFalse((res / "install").exists())
        self.assertIn("weight = 900", dry["entries"]["ox_inventory-items.lua"])
        run("add", "item", "bass", "--for", res, "--weight", 900, "--image", self.dir / "bass.png", code=0)
        run("add", "item", "rod", "--for", res, "--label", "Fishing rod", "--unique", "--usable", code=0)
        self.assertEqual({"README.md", "ox_inventory-items.lua", "qb-core-items.lua", "esx-items.sql", "images"}, {p.name for p in (res / "install").iterdir()})
        for file in ("ox_inventory-items.lua", "qb-core-items.lua"):
            self.assertEqual({"bass", "rod"}, set(content.table_keys(res / "install" / file, None)))
        self.assertEqual(2, (res / "install/esx-items.sql").read_text("utf-8").count("INSERT INTO `items`"))
        self.assertIn("already in", run("add", "item", "bass", "--for", res, code=2)["error"])
        self.assertEqual([], run("check", res, code=0)["findings"])
        self.assertIn("it belongs to item", run("add", "job", "tuner", "--for", res, code=2)["error"])
        self.assertIn("--server is missing", run("add", "job", "tuner", code=2)["error"])

    @needs("sim", "libs", "qbcore")
    def test_qbcore(self):
        self.server("qbcore/qb-core", "qbcore/qb-inventory")
        jobs = self.dir / "resources/qb-core/shared/jobs.lua"
        old = jobs.read_text(encoding="utf-8")
        r = self.add("job", "tuner", "--label", "LS Tuner's", "--grades", "Trainee:50, Boss:150:boss")
        self.assertEqual(jobs.read_text(encoding="utf-8").replace(r["entry"] + ",\n", ""), old, "nothing else changed")
        self.add("item", "turbo_kit", "--label", "Turbo", "--usable")
        self.add("vehicle", "mycar", "--price", 5000)
        self.add("gang", "aztecas", "--grades", "Soldier,Boss::boss")
        log = self.said("'qb-core'", "local S = exports['qb-core']:GetCoreObject().Shared print('got', S.Jobs.tuner.label, S.Jobs.tuner.grades['1'].isboss, "
                        "S.Jobs.police.label, S.Items.turbo_kit.useable, S.Vehicles.mycar.price, S.Gangs.aztecas.grades['1'].name)", "qbcore")
        self.assertRegex(log, r"got\s+LS Tuner's\s+true\s+Law Enforcement\s+true\s+5000\s+Boss")
        self.assertEqual(self.add("job", "tuner", "--grades", "A", code=2)["line"], r["line"])

    @needs("sim", "libs", "qbox")
    def test_qbox_and_ox_inventory(self):
        self.server("qbox/qbx_core", "libs/ox_inventory")
        self.add("job", "tuner", "--grades", "Trainee:50,Boss:150:boss")
        self.add("vehicle", "mycar", "--price", 5000)
        png(self.dir / "kit.png", 128, 128)
        self.add("item", "turbo_kit", "--label", "Turbo", "--weight", 900, "--image", self.dir / "kit.png")
        self.assertTrue((self.dir / "resources/ox_inventory/web/images/turbo_kit.png").is_file())
        self.assertIn("no item nothing", self.add("shop", "Bakery", "--sells", "nothing:1", "--at", "1,2,3", code=2)["error"])
        self.add("shop", "Bakery", "--sells", "turbo_kit:5,WEAPON_PISTOL:100", "--at", "vec3(25.7, -1347.3, 29.5)", "--group", "tuner:1")
        s = self.add("stash", "tunerbox", "--at", "1.0, 2.0, 3.0, 90.0", "--group", "nobody")
        self.assertIn("no job or gang 'nobody'", str(s["notes"]))
        log = self.said("'qbx_core', 'ox_inventory'", "print('got', exports.qbx_core:GetJob('tuner').grades[1].isboss, "
                        "exports.qbx_core:GetVehiclesByName('mycar').price, exports.ox_inventory:Items('turbo_kit').weight)", "qbox")
        self.assertRegex(log, r"got\s+true\s+5000\s+900")

    def sql_runs_twice(self, framework, files, lua):
        """The written SQL against the framework's own schema, as an administrator would import it, two times."""
        text = "\n".join((self.dir / "sql" / f).read_text(encoding="utf-8") for f in files)
        self.resource("run/sqlprobe", {"add.txt": text, "server.lua": f"""CreateThread(function()
    Wait(1500)
    for _ = 1, 2 do
        for statement in (LoadResourceFile(GetCurrentResourceName(), 'add.txt') .. '\\n'):gmatch('(.-);\\n') do MySQL.query.await(statement) end
    end
    {lua}
end)
"""}, "server_script '@oxmysql/lib/MySQL.lua'\ndependency 'oxmysql'")
        r = run("boot", self.dir / "run", "--framework", framework, "--players", 0, "--seconds", 6)
        # ND_Core 0e6caf79 itself throws on an empty database: it asks for _config/groups.json, which it does not ship
        self.assertEqual([e["message"] for e in r.get("errors", []) if "'_config.groups' not found" not in e["message"]], [])
        return "\n".join(str(x) for x in r["log"])

    @needs("sim", "libs", "esx")
    def test_esx_sql_reaches_the_framework(self):
        self.server("esx/esx_core/[core]/es_extended")
        self.add("job", "tuner", "--label", "O'Neil", "--grades", "Trainee:50,Boss:150:boss")
        self.add("item", "turbo_kit", "--label", "Turbo", "--weight", 2000)
        log = self.sql_runs_twice("esx", ["job-tuner.sql", "item-turbo_kit.sql"], """
    ExecuteCommand('refreshjobs') ExecuteCommand('refreshitems') Wait(500)
    local ESX = exports.es_extended:getSharedObject()
    print('got', ESX.DoesJobExist('tuner', 1), ESX.GetJobs().tuner.label, MySQL.scalar.await("SELECT COUNT(*) FROM job_grades WHERE job_name = 'tuner'"),
        ESX.GetItemLabel('turbo_kit'))""")
        self.assertRegex(log, r"got\s+true\s+O'Neil\s+2\s+Turbo")

    @needs("sim", "libs", "nd", "ox")
    def test_nd_and_ox_sql(self):
        for fw, folder, lua, want in (
                ("nd", "nd/ND_Core", "print('got', MySQL.scalar.await(\"SELECT COUNT(*) FROM nd_group_ranks WHERE group_name = 'tuner'\"))", r"got\s+2"),
                ("ox", "ox/ox_core", "print('got', MySQL.scalar.await(\"SELECT accountRole FROM ox_group_grades WHERE `group` = 'tuner' AND grade = 2\"))", r"got\s+owner")):
            with self.subTest(fw):
                shutil.rmtree(self.dir / "resources", ignore_errors=True)
                self.server(folder)
                self.add("job", "tuner", "--grades", "Trainee,Boss::boss")
                self.assertRegex(self.sql_runs_twice(fw, ["job-tuner.sql"], lua), want)
                self.assertIn("admin group", self.add("job", "admin", "--grades", "A:1:boss", code=2)["error"])

    def test_second_file_of_a_pair(self):
        """Boss menu and dealer: both files are edited, or none."""
        self.resource("resources/qb-core", {"shared/jobs.lua": "QBShared.Jobs = {}\n"})
        self.resource("resources/qb-management", {"config.lua": "Config = Config or {}\n\nConfig.BossMenus = {\n    police = {\n        vector3(447.16, -974.31, 30.47),\n    },\n}\n"})
        r = self.add("job", "tuner", "--grades", "Boss:1:boss", "--boss-at", "1.5, 2, 3")
        self.assertIn("    ['tuner'] = { vector3(1.5, 2.0, 3.0) },\n}", (self.dir / "resources/qb-management/config.lua").read_text(encoding="utf-8"), r)
        jobs = self.dir / "resources/qb-core/shared/jobs.lua"
        before = jobs.read_text(encoding="utf-8")
        (self.dir / "resources/qb-management/config.lua").write_text("Config.BossMenus = { ['late'] = {} }\n", encoding="utf-8")
        self.add("job", "late", "--grades", "Boss:1:boss", "--boss-at", "1, 2, 3", code=2)
        self.assertEqual(jobs.read_text(encoding="utf-8"), before)

    def test_qbox_menu_and_dealer(self):
        self.resource("resources/qbx_core", {"shared/jobs.lua": "return {\n}\n", "shared/vehicles.lua": "return {\n}\n"})
        self.resource("resources/qbx_management", {"config/server.lua": "return {\n    minutes = 30,\n    menus = {\n        lostmc = {\n            type = 'gang',\n        },\n    },\n}\n"})
        self.resource("resources/qbx_vehicleshop", {"config/shared.lua": "return {\n    vehicles = {\n        default = 'pdm',\n        models = {\n            alpha = 'luxury',\n        },\n    },\n}\n"})
        self.add("job", "tuner", "--grades", "Boss:1:boss", "--boss-at", "vec4(1, 2, 3, 90)")
        text = (self.dir / "resources/qbx_management/config/server.lua").read_text(encoding="utf-8")
        self.assertIn("\n        ['tuner'] = { coords = vec3(1.0, 2.0, 3.0), size = vec3(1.5, 1.5, 1.5), rotation = 90.0, type = 'job' },\n    },\n}", text)
        self.add("vehicle", "mycar", "--price", 5, "--shop", "luxury")
        self.assertIn("alpha = 'luxury',\n            mycar = 'luxury',\n        },", (self.dir / "resources/qbx_vehicleshop/config/shared.lua").read_text(encoding="utf-8"))

    def test_a_car_goes_to_the_shop_that_is_there(self):
        """The note named qbx_vehicleshop on a server that sells from the forge's own shop."""
        self.resource("resources/qbx_core", {"shared/vehicles.lua": "return {\n}\n"})
        self.assertIn("fivemforge new vehicle-shop", " ".join(self.add("vehicle", "mycar", "--price", 5)["notes"]))
        run("new", "vehicle-shop", "dealer", "--in", self.dir / "resources", "--set", "framework=qbox", code=0)
        notes = " ".join(self.add("vehicle", "yourcar", "--price", 7, "--category", "sports")["notes"])
        self.assertIn("dealer is the shop here", notes)
        self.assertIn("{ model = 'yourcar', price = 7, category = 'Sports' }", notes)
        self.assertNotIn("--shop", notes)

    @needs("esx")
    def test_esx_writes_sql(self):
        self.server("esx/esx_core/[core]/es_extended")
        r = self.add("job", "tuner", "--label", "O'Neil", "--grades", "Trainee:50,Boss:150:boss", "--society")
        self.assertIn("'O''Neil'", r["sql"])
        self.assertIn("('tuner', 1, 'boss', 'Boss', 150", r["sql"])
        self.assertTrue((self.dir / "sql/job-tuner.sql").is_file())
        self.assertEqual(self.add("gang", "x", "--grades", "a", code=2)["error"], "ESX has no gangs")

    def test_small_files_of_every_shape(self):
        self.resource("resources/qb-core", {"shared/gangs.lua": "QBShared = {}\nQBShared.Gangs = {}\n"})
        for body, want in (("{\n}\n", "{\n    ['x'] ="), ("{\n\ta = { label = 'A' },\n}\n", "\ta = { label = 'A' },\n\t['x'] ="),
                           ("{\n  a = { label = 'A' } -- the last, -- really\n\n  -- end\n}\n",
                            "a = { label = 'A' }, -- the last, -- really\n\n  -- end\n  ['x'] =")):
            f = self.write("resources/qb-core/shared/jobs.lua", "QBShared.Jobs = " + body)
            self.add("job", "x", "--grades", "A:1:boss")
            self.assertIn(want, f.read_text(encoding="utf-8"))
        before = f.read_text(encoding="utf-8")
        self.assertIn("entry", self.add("job", "y", "--grades", "A:1:boss", "--dry-run"))
        self.assertEqual(f.read_text(encoding="utf-8"), before)
        for bad in (("job", "Bad Name", "--grades", "A"), ("job", "ok"), ("job", "ok", "--grades", "A:x"), ("vehicle", "v"), ("stash", "s", "--at", "1,2,3")):
            self.add(*bad, code=2)

    def owned(self, framework, *args, **how):
        """`add owned-vehicle` next to the genuine framework, nothing written."""
        return run("add", "owned-vehicle", *args, "--server", FW / framework, "--dry-run", **how)

    @needs("sim", "libs", "esx", "qbcore", "qbox")
    def test_an_owned_vehicle_waits_in_the_garage(self):
        """The SQL or the call, run twice, then the garage template lists the car and brings it out with its colour."""
        saved = self.write("props.json", '{"model": 1, "color1": 12, "color2": 5, "modEngine": 3, "plate": "OLD"}')
        for fw, extra in (("esx", ()), ("qbcore", ("--garage", "motel")), ("qbox", ())):
            with self.subTest(fw):
                r = self.owned(fw, "sultan", "--character", "SOMEBODY", "--plate", "forge 1", "--props", saved, *extra)
                self.assertEqual((r["plate"], r["framework"]), ("FORGE 1", fw))
                run("new", "garage", f"garage_{fw}", "--set", f"framework={fw}", "--in", self.dir, code=0)
                if "sql" in r:
                    code = "for statement in (GIVE .. '\\n'):gmatch('(.-);\\n') do sim:sql(statement:gsub('SOMEBODY', p:character()), nil) end"
                else:
                    code = f"sim:eval('garage_{fw}', 'return ' .. GIVE:gsub('SOMEBODY', p:character()), nil)"
                spec = self.write(f"garage_{fw}/tests/garage_spec.lua", f"""local GIVE = [==[{r.get('sql') or r['lua']}]==]
it('drives', function()
    local sim = Sim.new()
    local place = sim:eval('garage_{fw}', 'return Config.Garages.motel.take')
    local p = sim:join('Ann'):login():setCoords(place)
    for _ = 1, 2 do {code} end
    local list = p:callback('garage_{fw}:list', 'motel').list
    expect(list):count(1)
    expect(list[1]):has({{ plate = 'FORGE 1', state = 'garaged', model = `sultan` }})
    expect(p:callback('garage_{fw}:take', 'motel', 'FORGE 1')):is('taken')
    sim:advance(1500)
    local car = p:entity().vehicle
    expect(car.model):is(`sultan`)
    expect(car.props.plate):matches('^FORGE 1')
    expect(p:eval('garage_{fw}', 'return {{ GetVehicleColours(GetVehiclePedIsIn(PlayerPedId(), false)) }}')):equals({{ 12, 5 }})
end)
""")
                done = run("test", spec)
                self.assertEqual((done["passed"], done["failed"]), (1, 0), done)

    @needs("sim", "libs", "nd", "ox")
    def test_an_owned_vehicle_on_ox_core_and_nd(self):
        self.resource("probe", {"server.lua": "-- the spec runs its code here\n"})
        for fw, garage, row in (("nd", (), "SELECT owner, stored, plate, properties AS saved FROM nd_vehicles"),
                                ("ox", ("--garage", "legion"), "SELECT owner, stored = 'legion' AS stored, plate, data AS saved FROM vehicles")):
            with self.subTest(fw):
                give = self.owned(fw, "sultan", "--character", "987654", "--plate", "FORGE1", *garage)["lua"]
                spec = self.write("probe/tests/probe_spec.lua", f"""it('is written', function()
    local sim = Sim.new()
    local p = sim:join('Ann'):login()
    sim:eval('probe', 'return ' .. ([==[{give}]==]):gsub('987654', p:character()), nil)
    local rows = sim:sql("{row}")
    expect(rows):count(1)
    expect(tostring(rows[1].owner)):is(tostring(p:character()))
    expect(rows[1].stored):is(1)
    expect(rows[1].plate):is('FORGE1')
    expect((json.decode(rows[1].saved).properties or json.decode(rows[1].saved)).model):is(`sultan`)
end)
""")
                done = run("test", spec, "--framework", fw)
                self.assertEqual((done["passed"], done["failed"]), (1, 0), done)

    @needs("esx", "qbcore", "qbox", "ox")
    def test_an_owned_vehicle_that_makes_no_sense(self):
        for fw, args, said in (
                ("esx", ("sultan",), "--character is missing"), ("ox", ("sultan", "--character", "char1:ab"), "not a character id"),
                ("qbcore", ("sultn", "--character", "A", "--garage", "x"), "did you mean sultan"),
                ("qbcore", ("sultan", "--character", "A"), "--garage is missing"), ("qbox", ("sultan", "--character", "A", "--garage", "moon"), "no garage 'moon'"),
                ("esx", ("sultan", "--character", "A", "--plate", "TOO LONG 9"), "not a plate"), ("esx", ("sultan", "--character", "A", "--props", "none.json"), "no such file")):
            with self.subTest(said):
                r = self.owned(fw, *args, code=2)
                self.assertIn(said, f"{r['error']} {r['fix']}")
        saved = self.write("props.json", '{"extras": {"1": 1}}')
        r = self.owned("esx", "sultan", "--character", "A", "--props", saved, code=2)
        self.assertIn("convert-props", r["next"], "0 and 1 of an extra are the other way round in each format")
        r = self.owned("esx", "sultan", "--character", "x' OR '1'='1")
        self.assertIn("'x'' OR ''1''=''1'", r["sql"])

    @needs("qbcore")
    def test_a_car_for_sale_that_cannot_spawn(self):
        self.server("qbcore/qb-core")
        r = self.add("vehicle", "mycar", "--price", 5000)
        self.assertIn("a car that cannot spawn", " ".join(r["notes"]))
        self.assertEqual(len(r["done_when"]), 4)
        meta = "<CVehicleModelInfo__InitDataList><InitDatas><Item><modelName>boat9</modelName><txdName>boat9</txdName><handlingId>BOAT9</handlingId>" \
               "<gameName>BOAT9</gameName><type>VEHICLE_TYPE_BOAT</type></Item></InitDatas></CVehicleModelInfo__InitDataList>"
        self.resource("resources/boats", {"data/vehicles.meta": meta}, "files { 'data/*.meta' } data_file 'VEHICLE_METADATA_FILE' 'data/vehicles.meta'")
        self.resource("resources/qb-vehicleshop", {"server.lua": "\n"})
        self.write("server.cfg", "ensure qb-core\nensure qb-vehicleshop\nensure boats\n")
        r = self.add("vehicle", "boat9", "--price", 5000, "--dry-run")
        self.assertIn("'boat'", r["entry"])
        self.assertIn("starts boats after qb-vehicleshop", " ".join(r["notes"]))


if __name__ == "__main__":
    unittest.main()

"""Population files, the reload table and the budgets. The population tests run on made-up files with the names of the game."""

import json
import sys
import unittest
import xml.etree.ElementTree as ET
from collections import Counter

from support import FIXTURES, Temp, needs, ready, run

sys.path[:0] = [str(FIXTURES / "assets"), str(FIXTURES / "clothing")]
import files as made  # noqa: E402
import shapes  # noqa: E402

from fivemforge import budgets, data, guides, population, reload  # noqa: E402
from fivemforge.clothing import check as clothes  # noqa: E402
from fivemforge.clothing import pack, ymt  # noqa: E402
from fivemforge.maps import check as maps  # noqa: E402
from fivemforge.resources import Resource  # noqa: E402
from fivemforge.util import joaat, read_text  # noqa: E402
from fivemforge.weapons import check as weapons  # noqa: E402

MIB = 4  # pages of made.rsc7 in one MiB
KNOWN = population.known()


# ---- made-up files of the game -------------------------------------------------------------------------------------------------------------


def groups_xml(change=None) -> str:
    """Every group of the game with one model in it, or two where a test wants to take one out."""
    root = ET.Element("CPopGroupList")
    for tag, names, model in (("pedGroups", KNOWN["ped_groups"], "a_m_m_tramp_01"), ("vehGroups", KNOWN["vehicle_groups"], "sultan")):
        part = ET.SubElement(root, tag, itemType="CPopulationGroup")
        for name in names:
            item = ET.SubElement(part, "Item")
            ET.SubElement(item, "Name").text = name
            models = ET.SubElement(item, "models", itemType="CPopModelAndVariations")
            for m in (model, *(["rumpo"] if name.startswith("veh_mid") else ["taxi"] if name == "veh_rich" else [])):
                entry = ET.SubElement(models, "Item")
                ET.SubElement(entry, "Name").text = m
                ET.SubElement(entry, "Variations")
            ET.SubElement(item, "flags").text = "POPGROUP_AMBIENT POPGROUP_SCENARIO"
    if change:
        change(root)
    return population.XML + ET.tostring(root, encoding="unicode")


def schedule(name: str, peds="ARMY 90 InCar_General 10", cars="VEH_MID_MP 70 VEH_POOR_MP 30", rows=12) -> str:
    row = f"      10 40 80 20 30 1 0 3 4 1  peds  {peds}  cars  {cars}"
    return "\n".join(["POP_SCHEDULE:", name, *[row] * rows, "END_POP_SCHEDULE", ""])


BOX = "".join(
    f'<{k} value="{v}" />' if not isinstance(v, str) or v in ("true", "false") else f"<{k}>{v}</{k}>"
    for k, v in {
        "vfxRegion": "vfxregioninfo_default",
        "plantsMgrTxdIdx": 7,
        "scumminessLevel": "SCUMMINESS_NICE",
        "lawResponseTime": "LAW_RESPONSE_DELAY_MEDIUM",
        "lawResponseType": "VEHICLE_RESPONSE_DEFAULT",
        "specialZoneAttribute": "SPECIAL_NONE",
        "vehDirtMin": 0,
        "vehDirtMax": 0,
        "vehDirtGrowScale": 1,
        "pedDirtMin": 0,
        "pedDirtMax": 0,
        "dirtRed": 60,
        "dirtGreen": 50,
        "dirtBlue": 40,
        "popRangeScaleStart": 0,
        "popRangeScaleEnd": 0,
        "popRangeMultiplier": 1,
        "popBaseRangeScale": 1,
        "mpGangTerritoryIndex": -1,
        "allowScenarioWeatherExits": "false",
        "allowHurryAwayToLeavePavement": "true",
    }.items()
)
CYCLE = "// a remark\n" + "\n".join(
    [schedule("DAVIS", cars="VEH_MID 70 VEH_POOR 30"), schedule("NET_DOWN_TOWN"), schedule("NET_ARMY"), schedule("NET_FREEWAY")]
)


class Game(Temp):
    """A folder with the five files, and a resource with population.json."""

    def setUp(self):
        super().setUp()
        self.write("game/popgroups.xml", groups_xml())
        self.write("game/popcycle.dat", CYCLE)
        boxes = [("Z_DAV1", "DAVIS"), ("Z_DAV2", "DAVIS"), ("Z_FREE", "DAVIS"), ("Z_PB1", "PBOX"), ("Z_ARM", "ARMYB")]
        self.write("game/popzone.ipl", "zone\n" + "".join(f"{b}, 0.0, 0.0, 0.0, 9.0, 9.0, 9.0, {z}, 0\n" for b, z in boxes) + "end\n")
        uses = {"Z_FREE": "NET_FREEWAY", "Z_ARM": "NET_ARMY"}
        rows = "".join(
            f"<Item><zoneName>{b}</zoneName><spName>davis</spName><mpName>{uses.get(b, 'NET_DOWN_TOWN').lower()}</mpName>{BOX}</Item>"
            for b, _ in boxes
        )
        self.write("game/zonebind.xml", f'{population.XML}<CPopZoneData><zones itemType="CPopZoneData__sZone">{rows}</zones></CPopZoneData>')
        self.write(
            "game/sp_manifest.xml",
            population.XML
            + """<CScenarioPointManifest><VersionNumber value="0" /><RegionDefs>
            <Item type="CScenarioPointRegionDef"><Name>platform:/levels/gta5/scenario/airport</Name>
            <AABB><min x="0" y="0" z="0" /><max x="1" y="1" z="1" /></AABB></Item>
            </RegionDefs><Groups><Item type="CScenarioPointGroup"><Name>marina</Name><EnabledByDefault value="false" /></Item></Groups>
            <InteriorNames><Item>v_abc</Item></InteriorNames></CScenarioPointManifest>""",
        )
        self.res = self.resource("abc_traffic", {"client.lua": "print('hi')\n"})

    def build(self, spec, code=0) -> dict:
        self.write("abc_traffic/population.json", spec if isinstance(spec, str) else json.dumps(spec))
        return run("population", "build", self.res, "--from", self.dir / "game", code=code)

    def text(self, name: str) -> str:
        return read_text(self.res / name)

    def models(self, group: str) -> list[str]:
        root = ET.fromstring(self.text("data/popgroups.xml").encode())
        return [m.findtext("Name") for i in root.iter("Item") if i.findtext("Name") == group for m in i.find("models") or ()]


class Groups(Game):
    def test_a_car_goes_into_the_group_and_its_online_twin(self):
        r = self.build({"vehicles": {"add": {"VEH_RICH": ["sultanrs", "My_Car"]}, "remove": ["rumpo"]}})
        self.assertEqual(self.models("veh_rich"), ["sultan", "taxi", "sultanrs", "my_car"])
        self.assertEqual(self.models("veh_rich_mp"), ["sultan", "sultanrs", "my_car"])
        self.assertNotIn("rumpo", self.text("data/popgroups.xml"))
        self.assertEqual(r["groups"]["veh_mid_mp"], ["-rumpo"])
        self.assertTrue(any("my_car" in n.lower() and "no model of the game" in n for n in r["notes"]), r["notes"])
        self.assertEqual(r["read_back"], "no findings")
        self.assertIn("`ensure`", r["after_a_change"])
        self.assertIn("in the game", r["not_tested"])
        self.assertIn("OverridePopGroups(nil)", self.text("client/popgroups.lua"))
        self.assertEqual(run("check", self.res, code=0)["warnings"], 0)

    def test_a_group_never_becomes_empty(self):
        r = self.build({"vehicles": {"remove": ["sultan"]}}, code=2)
        self.assertIn("is empty", r["error"])
        self.assertIn("Config.vehicles", r["fix"])
        self.assertFalse((self.res / "data").exists())

    def test_nameless_groups_stay_in_their_place(self):
        def nameless(root):
            root.find("pedGroups")[3].find("Name").text = "hash_12345678"

        self.write("game/popgroups.xml", groups_xml(nameless))
        r = self.build({"vehicles": {"add": {"veh_rich": ["sultanrs"]}}}, code=1)  # the fourth name is missing now, and says so
        self.assertEqual(ET.fromstring(self.text("data/popgroups.xml").encode()).find("pedGroups")[3].findtext("Name"), "unnamed_12345678")
        self.assertIn(KNOWN["ped_groups"][3], r["read_back"][0]["message"])

    def test_a_model_nobody_can_name_stops_the_build(self):
        def newer(root):
            root.find("vehGroups")[0].find("models")[0].find("Name").text = "hash_00000001"

        self.write("game/popgroups.xml", groups_xml(newer))
        r = self.build({"vehicles": {"add": {"veh_rich": ["sultanrs"]}}}, code=2)
        self.assertEqual(r["next"], "fivemforge vanilla index")


class Schedules(Game):
    def rows(self, name: str) -> list:
        cycle = population.Cycle(self.text("data/popcycle.dat"))
        self.assertEqual(cycle.problems, [])
        return cycle.schedules[name]

    def test_numbers_as_share_number_and_list(self):
        r = self.build({"schedules": {"net_down_town": {"cars": "50%", "peds": 3, "parked": list(range(12))}}})
        rows = self.rows("NET_DOWN_TOWN")
        self.assertEqual([x.numbers[:5] for x in rows[:2]], [[3, 40, 40, 0, 0], [3, 40, 40, 1, 1]])
        self.assertEqual(r["schedules"], {"NET_DOWN_TOWN": "changed"})
        self.assertIn("used by 2 zones", r["notes"][0])
        old, new = CYCLE.split("\n"), self.text("data/popcycle.dat").split("\n")
        self.assertEqual(sum(a != b for a, b in zip(old, new)), 12)  # nothing else is touched

    def test_groups_share_what_is_left(self):
        self.build({"schedules": {"NET_DOWN_TOWN": {"groups": {"veh_rich": 45, "ARMY": 33}}}})
        row = self.rows("NET_DOWN_TOWN")[0]
        self.assertEqual(row.cars, {"VEH_MID_MP": 39, "VEH_POOR_MP": 16, "VEH_RICH_MP": 45})  # 55 left, seven to three
        self.assertEqual(row.peds, {"InCar_General": 67, "ARMY": 33})

    def test_shares_always_make_100(self):
        for n in range(0, 101, 7):
            for now in ({"a": 33, "b": 33, "c": 34}, {"a": 1, "b": 99}, {"a": 70, "b": 40}):
                self.assertEqual(sum(population._shares("X", now, {"z": n}).values()), 100)
        self.assertEqual(population._shares("X", {"a": 60, "b": 40}, {"A": 100}), {"b": 0, "A": 100})

    def test_a_new_schedule_starts_as_a_copy(self):
        r = self.build({"schedules": {"ABC_DAVIS": {"from": "NET_DOWN_TOWN", "cars": 5}}})
        self.assertEqual([x.numbers[2] for x in self.rows("ABC_DAVIS")], [5] * 12)
        self.assertEqual([x.numbers[2] for x in self.rows("NET_DOWN_TOWN")], [80] * 12)
        self.assertEqual(r["schedules"], {"ABC_DAVIS": "new"})

    def test_a_story_mode_schedule_is_named_as_such(self):
        notes = self.build({"schedules": {"DAVIS": {"cars": 5}}})["notes"]
        self.assertIn("story mode", notes[0])
        self.assertIn("NET_DOWN_TOWN", notes[0])

    def test_many_new_ones_are_warned_about(self):
        spec = {"schedules": {f"ABC_{n}": {"from": "NET_ARMY"} for n in range(11)}}
        self.assertTrue(any("11 new schedules" in n for n in self.build(spec)["notes"]))


@needs("rage")
class Zones(Game):
    def test_a_zone_gets_its_own_schedule_and_the_freeway_stays(self):
        r = self.build({"schedules": {"ABC_DAVIS": {"from": "NET_DOWN_TOWN"}}, "zones": {"davis": "ABC_DAVIS"}})
        self.assertEqual(r["zones"], {"DAVIS": "ABC_DAVIS"})
        self.assertTrue(any("freeway" in n for n in r["notes"]))
        raw = (self.res / "data/zonebind.ymt").read_bytes()
        count = Counter({n: raw.count(joaat(n).to_bytes(4, "big")) for n in ("ABC_DAVIS", "NET_DOWN_TOWN", "NET_FREEWAY")})
        self.assertEqual(count, {"ABC_DAVIS": 4, "NET_DOWN_TOWN": 1, "NET_FREEWAY": 1})  # the hash of the name in lower case, twice per box
        self.assertIn("reconnect", r["after_a_change"])

    def test_points_make_a_region_and_one_more_line_in_the_manifest(self):
        r = self.build({"points": [{"type": "world_human_smoking", "at": [10.5, -20, 30, 270], "from": 8, "to": 22}]})
        self.assertEqual(r["files"], ["stream/abc_traffic_points.ymt", "sp_manifest.ymt"])
        raw = (self.res / "sp_manifest.ymt").read_bytes()
        self.assertIn(b"compcache:/abc_traffic/abc_traffic_points", raw)
        self.assertIn(b"platform:/levels/gta5/scenario/airport", raw)
        self.assertNotIn("stream/", self.text("fxmanifest.lua").split("-- files:")[1].split("\n", 1)[1])
        self.assertEqual(run("check", self.res, code=0)["errors"], 0)
        found = run("check", self.res, "--edition", "enhanced", code=1)["findings"]
        self.assertIn("SCENARIO-MANIFEST", {f["rule"] for f in found})

    def test_another_build_removes_what_the_last_one_wrote(self):
        self.build({"vehicles": {"add": {"veh_rich": ["sultanrs"]}}, "zones": {"PBOX": "NET_ARMY"}})
        first = self.text("fxmanifest.lua")
        self.build({"schedules": {"NET_ARMY": {"cars": 1}}})
        second = self.text("fxmanifest.lua")
        self.assertFalse((self.res / "data/zonebind.ymt").exists())
        self.assertFalse((self.res / "client/popgroups.lua").exists())
        self.assertEqual(second.count(population.BEGIN), 1)
        self.assertIn("ZONEBIND_FILE", first)
        self.assertNotIn("ZONEBIND_FILE", second)
        self.assertIn("client_script 'client.lua'", second)
        self.build({"schedules": {"NET_ARMY": {"cars": 1}}})
        self.assertEqual(self.text("fxmanifest.lua"), second)


class Points(unittest.TestCase):
    def test_the_grid_counts_points_cell_by_cell(self):
        size, bounds, order, ends = population.grid([(40.0, 5.0, False), (5.0, 5.0, True), (6.0, 40.0, False), (33.0, 1.0, False)])
        self.assertEqual((size, bounds), (32, (0, 1, 0, 1)))
        self.assertEqual(order, [1, 0, 3, 2])
        self.assertEqual(ends, [1 | 0x8000, 3, 4, 4])

    def test_cells_grow_with_the_area(self):
        far = [(-1900.0, -1900.0, False), (1900.0, 1900.0, False)]
        size, (x0, x1, y0, y1), _, ends = population.grid(far)
        self.assertEqual(size, 128)
        self.assertEqual(len(ends), (x1 - x0 + 1) * (y1 - y0 + 1))
        self.assertEqual(ends[-1], 2)

    def test_a_region_holds_the_points_and_where_they_look(self):
        rows = [
            {"type": "WORLD_HUMAN_SMOKING", "at": [1.0, 2.0, 3.0, 270.0], "from": 8, "to": 22, "far": True},
            {"type": "WORLD_HUMAN_LEANING", "at": [50.0, 2.0, 3.0, 90.0], "from": 0, "to": 24, "far": False},
        ]
        xml, box = population.region(rows)
        root = ET.fromstring(xml.encode())
        self.assertEqual([i.text for i in root.find("LookUps/TypeNames")], ["world_human_smoking", "world_human_leaning"])
        points = root.find("Points/MyPoints")
        self.assertAlmostEqual(float(points[0].find("vPositionAndDirection").get("w")), -1.570796, 5)
        self.assertAlmostEqual(float(points[1].find("vPositionAndDirection").get("w")), 1.570796, 5)
        self.assertEqual((points[0].findtext("Flags"), points[1].findtext("Flags")), ("ExtendedRange", ""))
        self.assertEqual(box, [0.0, 1.0, 2.0, 51.0, 3.0, 4.0])


class WrongInput(Game):
    def test_every_mistake_names_the_place_and_the_way_out(self):
        for spec, words in (
            ("{", "no valid JSON"),
            ([], "not an object"),
            ({}, "changes nothing"),
            ({"vehicle": {}}, "did you mean vehicles?"),
            ({"zones": []}, "wrong form"),
            ({"vehicles": {"plus": {}}}, "unknown key 'plus'"),
            ({"vehicles": {"add": ["x"]}}, "wrong form"),
            ({"vehicles": {"add": {"veh_ritch": ["x"]}}}, "did you mean veh_rich"),
            ({"vehicles": {"add": {"veh_rich": "x"}}}, "no list of names"),
            ({"vehicles": {"add": {"veh_rich": ["../x"]}}}, "no list of names"),
            ({"schedules": {"PBOX": {"cars": 1}}}, "its schedule is NET_DOWN_TOWN"),
            ({"schedules": {"NET_ARMY": 5}}, "wrong form"),
            ({"schedules": {"NET_ARMY": {"trucks": 5}}}, "unknown key 'trucks'"),
            ({"schedules": {"NET_ARMY": {"cars": "many"}}}, "cars is 'many'"),
            ({"schedules": {"NET_ARMY": {"cars": [1, 2]}}}, "12 numbers"),
            ({"schedules": {"NET_ARMY": {"cars": -1}}}, "cars is -1"),
            ({"schedules": {"NET_ARMY": {"cars": True}}}, "cars is True"),
            ({"schedules": {"NET_ARMY": {"from": "DAVIS"}}}, "exists already"),
            ({"schedules": {"ABC X": {"from": "DAVIS"}}}, "no good name"),
            ({"schedules": {"ABC_X": {"from": "NET_ARMI"}}}, "did you mean NET_ARMY"),
            ({"schedules": {"NET_ARMY": {"groups": {"veh_rich": 60, "veh_mid": 60}}}}, "120 percent"),
            ({"schedules": {"NET_ARMY": {"groups": {"veh_rich": "60"}}}}, "whole number of percent"),
            ({"schedules": {"NET_ARMY": {"groups": {"cars": 60}}}}, "no group 'cars'"),
            ({"zones": {"DAVIES": "NET_ARMY"}}, "did you mean DAVIS"),
            ({"zones": {"DAVIS": "ARMYB"}}, "its schedule is NET_ARMY"),
        ):
            with self.subTest(spec=spec):
                r = self.build(spec, code=2)
                self.assertIn(words, f"{r['error']} {r['fix']}")
                self.assertTrue(r["next"].startswith("fivemforge "))
        self.assertEqual([p.name for p in self.res.iterdir() if p.name in ("data", "stream")], [])

    @unittest.skipUnless("scenarios" in data.available(), "fivemforge setup gamedata")
    def test_points(self):
        good = {"type": "WORLD_HUMAN_SMOKING", "at": [1, 2, 3, 4]}
        for change, words in (
            ({"type": "WORLD_HUMAN_SMOKIN"}, "did you mean WORLD_HUMAN_SMOKING"),
            ({"at": [1, 2, 3]}, "four numbers"),
            ({"at": [1, 2, "3", 4]}, "four numbers"),
            ({"at": [90000, 2, 3, 4]}, "four numbers"),
            ({"from": 25}, "0 to 24"),
            ({"form": 8}, "wrong form"),
        ):
            r = self.build({"points": [good, good | change]}, code=2)
            self.assertIn("number 2", r["error"])
            self.assertIn(words, f"{r['error']} {r['fix']}")

    def test_folders(self):
        self.assertIn("new population", run("population", "build", self.dir / "nowhere", code=2)["next"])
        self.assertIn("new population", run("population", "build", code=2)["next"])
        self.write("abc_traffic/population.json", '{"zones": {"DAVIS": "NET_ARMY"}}')
        self.assertIn("no folder", run("population", "build", self.res, "--from", self.dir / "nowhere", code=2)["error"])
        self.assertIn("update.rpf", run("population", "build", self.res, "--from", self.res, code=2)["fix"])
        self.write("loose/population.json", '{"zones": {"DAVIS": "NET_ARMY"}}')
        self.assertIn("no fxmanifest.lua", run("population", "build", self.dir / "loose", "--from", self.dir / "game", code=2)["error"])
        self.assertIn("info or build", run("population", "bild", "x", code=2)["fix"])


class Info(Game):
    def info(self, word: str, code=0) -> dict:
        return run("population", "info", word, "--from", self.dir / "game", code=code)

    def test_a_zone_says_who_shares_its_schedule_and_how_to_change_it_alone(self):
        r = self.info("davis")
        self.assertEqual((r["schedule"], r["shared_with"], r["also_in_it"]), ("NET_DOWN_TOWN", ["PBOX"], ["NET_FREEWAY"]))
        self.assertEqual(r["every_two_hours_from_midnight"]["cars"].split(), ["80"] * 12)
        self.assertEqual(r["percent_on_average"]["cars"], {"VEH_MID_MP": 70, "VEH_POOR_MP": 30})
        if ready("rage"):
            self.build(r["population_json_for_this_zone_alone"])  # what it offers works as it is

    def test_groups_models_and_schedules(self):
        self.assertIn("rumpo", self.info("veh_mid")["models"])
        self.assertEqual(self.info("rumpo")["groups"], ["veh_mid", "veh_mid_mp"])
        self.assertIn("never comes by itself", self.info("adder")["groups"])
        self.assertIn("ARMYB", self.info("NET_ARMY")["zones"])
        self.assertIn("did you mean", self.info("veh_ritch", code=2)["fix"])

    def test_the_shipped_names(self):
        self.assertEqual(KNOWN["zones"]["DAVIS"], ["NET_DOWN_TOWN"])
        every = {s for uses in KNOWN["zones"].values() for s in uses} | set(KNOWN["uneven"])
        self.assertLessEqual(every, set(KNOWN["schedules"]))
        self.assertFalse([n for part in KNOWN.values() if isinstance(part, list) for n in part if n.startswith("hash_")])
        self.assertLess(len(json.dumps(run("population", "info", code=0))), 8192)


class Judging(Game):
    def rules(self, **options) -> list[tuple]:
        return [(f["rule"], f["level"]) for f in run("check", self.res, **options)["findings"]]

    def test_good_files_have_no_findings(self):
        self.assertEqual(population.judge_cycle(CYCLE), [])
        self.assertEqual(population.judge_groups(groups_xml()), [])

    def test_popcycle(self):
        for text, words, level in (
            ("", "no schedule", "error"),
            (schedule("ABC", rows=11), "11 rows", "error"),
            (schedule("ABC", cars="VEH_MID 70 VEH_POOR 20"), "add up to 90", "warning"),
            (schedule("ABC", cars="VEH_MIDD 100"), "no population group VEH_MIDD", "error"),
            (schedule("ABC", cars="VEH_MID"), "not `<10 numbers>", "error"),
            (schedule("ABC").replace("10 40", "40"), "9 numbers", "error"),
            (schedule("ABC").replace("END_POP_SCHEDULE", ""), "no END_POP_SCHEDULE", "error"),
            (schedule("ABC") + "\n" + schedule("abc"), "a second schedule", "error"),
            ("hello\n" + schedule("ABC"), "outside of a schedule", "error"),
        ):
            with self.subTest(words=words):
                rows = population.judge_cycle(text)
                self.assertTrue(any(words in r[2] and r[4] == level for r in rows), rows)
        self.assertEqual(population.judge_cycle(schedule("ABC", cars="MY_CARS 100"), ["my_cars", "army", "incar_general"]), [])

    def test_popgroups(self):
        def add(model):
            def change(root):
                entry = ET.SubElement(root.find("vehGroups")[0].find("models"), "Item")
                ET.SubElement(entry, "Name").text = model

            return change

        for text, rule, words, level in (
            ("<a", "POP-GROUPS", "no valid XML", "error"),
            ("<CPopZoneData />", "POP-GROUPS", "<CPopGroupList>", "error"),
            (groups_xml(lambda r: r.find("vehGroups").remove(r.find("vehGroups")[0])), "POP-GROUPS", "1 of its groups are missing", "error"),
            (groups_xml(lambda r: r.find("vehGroups")[0].find("models").clear()), "POP-GROUPS", "has no models", "error"),
            (groups_xml(add("hash_12345678")), "POP-GROUPS", "unresolved", "error"),
            (groups_xml(add("sultann")), "POP-MODEL", "sultann is no model", "warning"),
            (groups_xml(add("zz_unheard_of_9")), "POP-MODEL", "nor in this resource", "info"),
            (
                groups_xml(lambda r: setattr(r.find("pedGroups")[0].find("flags"), "text", "POPGROUP_GANG")),
                "POP-GROUPS",
                "no flag POPGROUP_GANG",
                "error",
            ),
        ):
            with self.subTest(words=words):
                self.assertTrue(
                    any(r[0] == rule and words in r[2] and r[4] == level for r in population.judge_groups(text)), population.judge_groups(text)
                )
        rows = population.judge_groups(groups_xml(add("zz_mine")), own=["zz_mine"])
        self.assertEqual([(r[0], r[4]) for r in rows], [("POP-GROUPS", "warning")])  # known, but its online twin lacks it
        self.assertIn("_mp", rows[0][2])

    def test_check_reads_the_files_of_a_resource(self):
        lua = "OverridePopGroups('data/popgroups.xml')\n"
        self.write("abc_traffic/client.lua", lua)
        self.assertEqual(sorted(self.rules()), [("POP-OVERRIDE", "error"), ("POP-OVERRIDE", "warning")])  # no such file, never given back
        self.write("abc_traffic/data/popgroups.xml", groups_xml())
        self.assertIn(("POP-OVERRIDE", "error"), self.rules())  # there, but clients do not get it
        self.write(
            "abc_traffic/client.lua",
            lua + "AddEventHandler('onResourceStop', function(name)\n    if name == GetCurrentResourceName() then OverridePopGroups(nil) end\nend)\n",
        )
        manifest = self.text("fxmanifest.lua")
        self.write("abc_traffic/fxmanifest.lua", manifest + "file 'data/popgroups.xml'\n")
        self.assertEqual(self.rules(), [])
        self.write("abc_traffic/data/popcycle.dat", schedule("ABC", rows=3))
        self.write("abc_traffic/fxmanifest.lua", manifest + "files { 'data/*' }\ndata_file 'POPSCHED_FILE' 'data/popcycle.dat'\n")
        self.assertEqual(self.rules(), [("POP-CYCLE", "error")])

    def test_scenario_manifests(self):
        line = "file 'sp_manifest.ymt'\ndata_file 'SCENARIO_POINTS_OVERRIDE_PSO_FILE' 'sp_manifest.ymt'\n"
        plain = self.text("fxmanifest.lua")
        self.write("abc_traffic/fxmanifest.lua", plain + line)
        (self.res / "sp_manifest.ymt").write_bytes(b"PSIN" + b"\0compcache:/abc_traffic/abc_points\0compcache:/old_name/abc_points\0")
        messages = " ".join(f["message"] for f in run("check", self.res)["findings"] if f["rule"] == "SCENARIO-MANIFEST")
        self.assertIn("abc_points is not in stream/", messages)
        self.assertIn("a resource old_name", messages)
        (self.res / "sp_manifest.ymt").write_bytes(made.rsc7(2))
        self.assertIn("this is a region", " ".join(f["message"] for f in run("check", self.res)["findings"]))
        (self.res / "sp_manifest.ymt").write_bytes(b"PSIN")
        self.assertEqual([r for r in self.rules() if r[0] == "SCENARIO-MANIFEST"], [])
        other = self.resource("abc_other", {"client.lua": "print('hi')\n"}, line)
        (other / "sp_manifest.ymt").write_bytes(b"PSIN")
        self.write("server.cfg", "ensure abc_other\nensure abc_traffic\n")
        rows = [f for f in run("check", self.dir)["findings"] if f["rule"] == "SCENARIO-MANIFEST"]
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("only one counts", rows[0]["message"])


# ---- reload --------------------------------------------------------------------------------------------------------------------------------


class Reload(Temp):
    def test_the_table_is_sound(self):
        types = {r[0] for r in data.table("data-files").rows}
        for id, r in reload.rows().items():
            with self.subTest(row=id):
                self.assertTrue(r["title"] and r["why"] and {r["try"], r["live"]} <= set(reload.ORDER))
                self.assertLessEqual(reload.ORDER.index(r["try"]), reload.ORDER.index(r["live"]))
                self.assertLessEqual(set(r.get("types", ())), types)
        every = [t for r in reload.rows().values() for t in r.get("types", ())]
        self.assertEqual(len(every), len(set(every)))

    def test_the_guide_shows_the_same_table(self):
        self.assertIn(reload.table(), guides.guides()["reload"]["body"])

    def test_lines(self):
        self.assertIn("players reconnect", reload.line("weapon"))
        self.assertTrue(reload.line("script", "enhanced").startswith("`ensure`"))
        for id, r in reload.rows().items():
            if id not in ("script", "manifest", "server"):
                self.assertTrue("reconnect" in reload.line(id, "enhanced") or r["try"] == "restart", id)
        self.assertEqual(reload.note(), {})
        self.assertEqual(reload.note("script", "weapon"), {"after_a_change": reload.line("weapon")})

    def test_files_find_their_row(self):
        for name, id in (
            ("a.ydr", "model"),
            ("A.YTD", "model"),
            ("mp_f_freemode_01_abc^jbib_000_u.ydd", "clothing"),
            ("mp_f_freemode_01_abc^jbib_diff_000_a_uni.ytd", "clothing-texture"),
            ("notes.txt", None),
        ):
            self.assertEqual(reload.kind(name), id, name)
        self.assertEqual(reload.kind("", "popsched_file"), "population")

    def test_check_names_what_a_change_needs(self):
        quiet = self.resource("abc script", {"client.lua": "print('hi')\n"})
        self.write("abc script/tests/a_spec.lua", "it('is', function() end)\n")
        self.assertTrue(run("check", quiet)["next"].endswith('abc script"'), "a path with a space is quoted")
        self.assertNotIn("after_a_change", run("check", quiet, code=0))
        res = self.resource("abc_props", {"client.lua": "print('hi')\n"})
        (res / "stream").mkdir()
        (res / "stream/abc.ydr").write_bytes(made.rsc7(165))
        said = run("check", res, code=0)["after_a_change"]
        self.assertEqual(said, reload.of(Resource(res)))
        self.assertIn("`ensure`", said)
        self.assertIn("reconnect", run("check", res, "--edition", "enhanced")["after_a_change"])
        self.write("server.cfg", "ensure abc_props\n")
        self.assertIn("abc_props", run("check", self.dir)["after_a_change"])

    @needs("rage")
    def test_a_command_that_writes_files_says_it_too(self):
        run("new", "map", "abc_map", "--in", self.dir, code=0)
        r = run("map", "build", self.dir / "abc_map/map.json", "--out", self.dir / "abc_map", code=0)
        self.assertEqual(r["after_a_change"], reload.note_of(self.dir / "abc_map/stream")["after_a_change"])

    def test_explain_uses_the_same_words(self):
        item = run("explain", "Keeping existing #typ abc_bar as it is in use", code=0)["items"][0]
        self.assertEqual(item["after_a_change"], reload.line("interior"))
        for text, words in (
            ("in data file mounter CPopulationDataFileMounter", "population build"),
            ("CScenarioPointRegionDef", "sp_manifest.ymt"),
            ("ERR_STR_PACK_2", "sv_enforceGameBuild"),
        ):
            self.assertIn(words, run("explain", text, code=0)["items"][0]["fix"])


# ---- budgets -------------------------------------------------------------------------------------------------------------------------------


class Budgets(Temp):
    def test_the_table_is_sound(self):
        for name, kind in budgets.TABLE["kinds"].items():
            for part in (kind, *kind.get("slots", {}).values()):
                for measure, row in part.items():
                    if measure in budgets.UNITS:
                        with self.subTest(kind=name, measure=measure):
                            self.assertEqual(len(row), 3)
                            self.assertEqual(row, sorted(row))
        self.assertEqual(budgets.SERVER, [16, 32, 48, 64])

    def test_words(self):
        self.assertIsNone(budgets.judge("prop", "triangles", 7000))
        self.assertEqual(budgets.judge("prop", "triangles", 7001)[0], "info")
        level, text = budgets.judge("prop", "triangles", 60000)
        self.assertEqual((level, text), ("warning", "60,000 triangles; half of the game's props stay below 616, the line is 48,000"))
        self.assertIn("clothes of the slot jbib stay below 2,534", budgets.judge("clothing", "triangles", 9000, "jbib")[1])
        self.assertEqual([budgets.number(n) for n in (0.22, 5.5, 7, 48000, 1.04)], ["0.22", "5.5", "7", "48,000", "1"])

    def props(self, size: int) -> list[dict]:
        res = self.resource("abc_props", {"client.lua": "print('hi')\n"})
        (res / "stream").mkdir(exist_ok=True)
        (res / "stream/abc.ydr").write_bytes(made.rsc7(165, 1, size * MIB))
        return run("check", res)["findings"]

    def test_check_puts_the_median_beside_a_large_file(self):
        row = next(f for f in self.props(20) if f["rule"] == "STREAM-SIZE")
        self.assertIn("half of the game's texture files of props stay below 0.32", row["message"])
        self.assertEqual([f for f in self.props(1) if f["rule"] == "STREAM-SIZE"], [])

    def test_maps_count_memory_not_the_file(self):
        (self.dir / "abc.ydr").write_bytes(made.rsc7(165, 1, 20 * MIB))
        row = maps.sizes(maps.files(self.dir), self.dir)[0]
        self.assertEqual(row.rule, "MAP-SIZE")
        self.assertIn("20 MiB in one file; half of the game's props stay below", row.message)

    @needs("rage")
    def test_clothes(self):
        def rules(triangles: int, slot="jbib", lods=("high", "medium", "low")) -> dict:
            path = shapes.model(self.dir / f"{slot}_000_u.ydd", slot, lods=lods, rings=triangles)
            return {f["rule"]: (f["level"], f["message"]) for f in clothes.model(path, pack.Item(slot, path, [], ymt.Row(mods=(0, 0, 0, 0, 0.0))))}

        self.assertNotIn("CLOTH-HEAVY", rules(8))
        level, text = rules(400)["CLOTH-HEAVY"]
        self.assertEqual(level, "warning")
        self.assertIn("slot jbib", text)

    def test_a_heavy_car_and_a_heavy_weapon(self):
        res = self.resource(
            "abc_car", {"client.lua": "print('hi')\n"}, "file 'data/vehicles.meta'\ndata_file 'VEHICLE_METADATA_FILE' 'data/vehicles.meta'"
        )
        self.write(
            "abc_car/data/vehicles.meta",
            "<CVehicleModelInfo__InitDataList><InitDatas><Item><modelName>abccar</modelName><txdName>abccar</txdName>"
            "<handlingId>ADDER</handlingId></Item></InitDatas></CVehicleModelInfo__InitDataList>",
        )
        (res / "stream").mkdir()
        (res / "stream/abccar.yft").write_bytes(made.rsc7(162, 20 * MIB, 0))
        (res / "stream/abccar.ytd").write_bytes(made.rsc7(13, 1, 20 * MIB))
        rows = [f for f in run("check", res, "--limit", 50)["findings"] if f["rule"] == "VEHICLE-HEAVY"]
        self.assertEqual([f["level"] for f in rows], ["warning"])
        self.assertIn(budgets.usual("vehicle", "mib"), rows[0]["message"])

        ydr = self.dir / "w_ar_abc.ydr"
        ydr.write_bytes(made.rsc7(165, 1, 0))
        self.assertEqual(weapons.weight(ydr, "stream/w_ar_abc.ydr", {}, "w_ar_abc", 500), [])
        heavy = weapons.weight(ydr, "stream/w_ar_abc.ydr", {}, "w_ar_abc", 500000)
        self.assertEqual((heavy[0][0], heavy[0][5]), ("WEAPON-HEAVY", "warning"))
        self.assertIn(budgets.usual("weapon", "triangles"), heavy[0][3])


if __name__ == "__main__":
    unittest.main()

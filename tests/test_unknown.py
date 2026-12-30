"""A framework nobody documented: what `survey` reads out of it, the map it writes, and `boot` that gets past its character screen.

fixtures/unknown is an invented server: a core with an import file, settings in the database, tables named in every way SQL allows,
routing buckets that meet, and a manifest in a category folder.
"""

import json
import unittest

from support import FIXTURES, Temp, needs, run

from fivemforge import luaparse, sqltables
from fivemforge.constants import Constants
from fivemforge.projectmap import MARK
from fivemforge.unknown import buckets

SERVER = FIXTURES / "unknown"


class Survey(Temp):
    @classmethod
    def setUpClass(cls):
        cls.brief, cls.full = run("survey", SERVER, code=0), run("survey", SERVER, "--full", code=0)

    def test_the_core_and_the_ways_to_it(self):
        core = self.brief["core"]
        self.assertEqual(("ember_core", 4), (core["resource"], core["used_by"]))
        self.assertEqual(
            {
                "import_file": [{"line": "shared_script '@ember_core/shared/import.lua'", "used_by": 3, "gives_the_global": "Ember"}],
                "core_object": ["exports['ember_core']:GetCore(), used by 1"],
            },
            core["ways_in"],
        )
        self.assertEqual("fivemforge guide custom-framework", self.brief["next"])
        self.assertEqual(4, self.brief["most_used"]["ember_core"], "an import counts as use")

    def test_all_with_full(self):
        self.assertEqual(["ember_bank", "ember_garage", "ember_homes", "ember_motel"], self.full["core"]["users"])
        self.assertNotIn("users", self.brief["core"])
        self.assertEqual(6, len(self.full["all"]))

    def test_a_player_object_with_methods_is_still_a_copy(self):
        player = self.brief["core"]["player_object"]
        self.assertTrue(player["outside_the_core"].startswith("a copy with methods"), player)
        self.assertEqual(["ember_core/shared/import.lua:12", "ember_core/shared/import.lua:11"], player["read"])

    def test_a_plain_export_gives_a_copy(self):
        self.resource("core", {"server.lua": "local people = {}\nexports('GetPlayer', function(id) return people[id] end)\n"})
        for i in range(3):
            self.resource(
                f"job{i}", {"server.lua": "RegisterCommand('pay" + str(i) + "', function(source) print(exports.core:GetPlayer(source)) end)\n"}
            )
        core = run("survey", self.dir, code=0)["core"]
        self.assertEqual((core["resource"], core["used_by"], core["ways_in"]), ("core", 3, {"exports": {"GetPlayer": 3}}))
        self.assertTrue(core["player_object"]["outside_the_core"].startswith("a copy: "), core)
        self.assertEqual(["GetPlayer"], core["player_object"]["exports"])

    def test_a_server_without_a_core_has_none(self):
        for i in range(4):
            self.resource(f"alone{i}", {"server.lua": "print(1)\n"})
        self.assertNotIn("core", run("survey", self.dir, code=0))

    def test_exactly_the_tables_that_exist(self):
        tables = run("survey", SERVER, "--table", "nothing_like_it", code=1)["all_tables"]
        self.assertEqual(
            [
                "ember_accounts",
                "ember_cars",
                "ember_faces",
                "ember_garage_*",
                "ember_garage_spots",
                "ember_locks",
                "ember_looks_*",
                "ember_moves",
                "ember_offers",
                "ember_people",
                "ember_settings",
                "ember_votes",
                "users",
            ],
            tables,
        )
        self.assertEqual(13, self.brief["tables"])

    def test_who_creates_writes_and_reads_a_table(self):
        t = run("survey", SERVER, "--table", "EMBER_PEOPLE", code=0)
        self.assertEqual({"ember_core": ["ember_core/sql/ember.sql:2"]}, t["created"])
        self.assertEqual(
            {
                "ember_bank": ["ember_bank/server/bank.lua:10"],
                "ember_core": ["ember_core/server/players.lua:16"],
                "ember_garage": ["ember_garage/server/cars.lua:16"],
            },
            t["written_by"],
        )
        self.assertEqual({"ember_core": ["ember_core/server/players.lua:9"]}, t["read_by"])
        self.assertEqual(["id int", "license varchar(60)", "money int", "seen timestamp"], t["columns"])

    def test_what_the_tables_warn_about(self):
        notes = self.full["table_notes"]
        self.assertEqual(["ember_bank", "ember_core", "ember_garage"], notes["written_by_several"]["ember_people"])
        self.assertEqual(
            {"ember_bank": ["balance int", "iban varchar(20)"], "ember_looks": ["iban varchar(34)", "owner int"]},
            notes["defined_differently"]["ember_accounts"],
        )
        self.assertEqual({"ember_faces", "ember_locks", "ember_moves", "ember_offers"}, set(notes["used_but_created_nowhere_here"]))
        self.assertEqual(["users"], notes["only_in_code_for_other_frameworks"])
        self.assertEqual(["ember_garage_*", "ember_looks_*"], notes["names_put_together_at_runtime"])

    def test_where_settings_live(self):
        s = self.full["settings_live_in"]
        self.assertEqual(
            [{"table": "ember_settings", "resource": "ember_core", "read_at": "ember_core/server/settings.lua:12", "wins": "database, as it looks"}],
            s["database"],
        )
        self.assertEqual({"ember_motel": ["data/rooms.json"]}, s["files_the_server_writes"])

    def test_routing_buckets_and_where_they_meet(self):
        b = self.full["routing_buckets"]
        self.assertEqual(
            [("ember_homes", "40000 + a number"), ("ember_motel", "40000 + a running number"), ("ember_homes", "60000 + player id")],
            [(x["resource"], x["buckets"]) for x in b["ranges"]],
        )
        self.assertEqual(1, len(b["overlaps"]), b)
        self.assertIn("ember_homes and ember_motel both count from 40000", b["overlaps"][0])

    def test_ranges_that_do_not_meet(self):
        def row(base, by):
            return [{"base": base, "by": by, "at": "x:1"}]

        for one, two, meet in (
            (row(1000, "player id"), row(1500, "player id"), True),
            (row(1000, "player id"), row(9000, "player id"), False),
            (row(7, ""), row(8, ""), False),
            (row(7, ""), row(7, ""), True),
            (row(0, "player id"), row(0, "player id"), False),
        ):
            with self.subTest(one=one, two=two):
                self.assertEqual(meet, "overlaps" in buckets({"a": one, "b": two}))

    def test_a_manifest_in_a_category_hides_nothing(self):
        self.assertEqual(6, self.brief["resources"])
        self.assertEqual(["[ember]"], self.brief["ignored_manifests"]["in"])
        self.assertEqual(6, run("check", SERVER / "resources" / "[ember]", code=None)["resources"])

    def test_two_copies_are_told_apart_by_their_folders(self):
        for where in ("[live]", "[old]"):
            for name in ("shop", "bank"):
                self.resource(f"{where}/{name}", {"server.lua": "print(1)\n"})
        rows = run("survey", self.dir, "--clashes", code=1)["clashes"]
        self.assertEqual([("resource name", ["[live]", "[old]"], ["shop"])], [(c["kind"], c["in"], c["also"]) for c in rows], "one cause, one row")

    def test_short_by_default(self):
        self.assertLess(len(json.dumps(self.brief)), 8000)
        self.assertNotIn("all", self.brief)


class Map(Temp):
    def test_the_map_keeps_the_notes(self):
        out = self.dir / "MAP.md"
        first = run("survey", SERVER, "--map", out, code=0)
        self.assertEqual((6, 13), (first["resources"], first["tables"]))
        text = out.read_text(encoding="utf-8")
        for part in (
            "## The core",
            "`shared_script '@ember_core/shared/import.lua'`",
            "| `ember_people` | ember_core/sql/ember.sql |",
            "40000 + a running number",
            "data/rooms.json",
            "## Clashes" if first.get("clashes") else "## Resources",
            "How does a player get a character",
        ):
            self.assertIn(part, text)
        self.assertNotIn(str(SERVER.parent), text, "no path of this PC")
        out.write_text(text.split("## Notes")[0] + "## Notes\n\nMoney goes through one function.\n", encoding="utf-8", newline="\n")
        self.assertEqual("kept", run("survey", SERVER, "--map", out, code=0)["notes"])
        again = out.read_text(encoding="utf-8")
        self.assertTrue(again.endswith("## Notes\n\nMoney goes through one function.\n"))
        self.assertEqual(text.split("## Notes")[0], again.split("## Notes")[0])

    def test_files_of_others_are_safe(self):
        mine = self.write("README.md", "# Mine\n")
        self.assertIn("was not written by this command", run("survey", SERVER, "--map", mine, code=2)["error"])
        self.assertEqual("# Mine\n", mine.read_text(encoding="utf-8"))
        run("survey", SERVER, "--map", mine, "--force", code=0)
        self.assertIn(MARK, mine.read_text(encoding="utf-8"))
        self.assertIn(".md", run("survey", SERVER, "--map", self.dir / "map.lua", code=2)["fix"])
        self.assertIn("no such folder", run("survey", SERVER, "--map", self.dir / "nowhere" / "map.md", code=2)["error"])


class Sql(unittest.TestCase):
    def test_statements(self):
        for sql, created, written, read in (
            ("SELECT * FROM `a` x JOIN b ON x.id = b.id LEFT JOIN db.c USING (id)", "", "", "a b c"),
            ("SELECT * FROM a, b AS two, (SELECT max(id) FROM c) d WHERE a.id IN (SELECT id FROM e)", "", "", "a b c e"),
            ("INSERT INTO a (id, balance) VALUES (?, ?) ON DUPLICATE KEY UPDATE balance = VALUES(balance)", "", "a", ""),
            ("INSERT IGNORE INTO a SELECT * FROM b", "", "a", "b"),
            ("REPLACE INTO `a` VALUES (1)", "", "a", ""),
            ("UPDATE a SET note = 'FROM b', seen = CURRENT_TIMESTAMP WHERE id = 1 -- FROM c", "", "a", ""),
            ("DELETE FROM a WHERE EXTRACT(DAY FROM born) = 1 AND TRIM(LEADING '0' FROM plate) = ?", "", "a", ""),
            ("WITH newest AS (SELECT * FROM a) SELECT * FROM newest", "", "", "a"),
            ("SELECT * FROM information_schema.COLUMNS WHERE TABLE_NAME = 'a'", "", "", ""),
            ("ALTER TABLE a ADD COLUMN IF NOT EXISTS b INT", "", "a", ""),
            ("CREATE TABLE IF NOT EXISTS a (id INT, KEY `from` (id), FOREIGN KEY (id) REFERENCES b(id))", "a", "", ""),
        ):
            with self.subTest(sql):
                t = sqltables.read(sql)
                self.assertEqual((set(created.split()), set(written.split())), (set(t.created), t.written))
                self.assertLessEqual(set(read.split()), t.read)
                self.assertEqual(set(f"{created} {written} {read}".split()), t.names() - ({"b"} if "REFERENCES" in sql else set()))

    def test_columns(self):
        t = sqltables.read(
            "CREATE TABLE `a` (`id` INT(11) NOT NULL AUTO_INCREMENT, name VARCHAR(20) DEFAULT 'x, y', kind ENUM('a','b'), PRIMARY KEY (`id`), INDEX i (name));"
        )
        self.assertEqual(["id", "name", "kind"], [c.split()[0] for c in t.created["a"]])


class Known:
    """What Constants needs of a file."""

    def __init__(self, text: str):
        self.text, self.nodes = text, list(luaparse.walk(luaparse.parse(text)))


class Texts(unittest.TestCase):
    def last(self, *texts: str) -> list[str]:
        """What the argument of the last `use(...)` can be."""
        files = [Known(t) for t in texts]
        call = [n for n in files[-1].nodes if n.k == "Call" and luaparse.callee(n) == "use"][-1]
        return Constants(files).texts(call.args[0], files[-1])

    def test_what_a_text_can_be(self):
        for want, *texts in (
            (["kit_cars"], "local T = 'cars' use('kit_' .. T)"),
            (["kit_cars"], "Config = { Tables = { Cars = 'kit_cars' } }", "local cfg = Config use(cfg.Tables.Cars)"),
            (["a", "b"], "for _, t in ipairs({ 'a', 'b' }) do use(t) end"),
            (["a", "b"], "local function make(t) use(t) end make('a') make('b')"),
            (["x \0 y"], "use(('x %s y'):format(somebody()))"),
            (["100% a"], "use(string.format('100%% %s', 'a'))"),
            (["\0"], "use(anything)"),
        ):
            with self.subTest(texts[-1]):
                self.assertEqual(sorted(want), sorted(self.last(*texts)))

    def test_a_circle_ends(self):
        self.assertIsInstance(self.last("local a = 'x' a = a .. a use(a .. a)"), list)


CLAIMS = """it('says the truth', function()
    local nan, has = 0 / 0, 100
    expect(nan < 1 or nan > has):is(false)
    expect(nan > 0 and nan <= has):is(false)
    expect(has - nan ~= has - nan):is(true)
    expect(math.floor(nan) ~= math.floor(nan)):is(true)
    expect(tonumber(nan) ~= tonumber(nan)):is(true)
    expect(math.max(1, math.min(nan, 10))):is(1)
    expect(math.min(10, math.max(nan, 1))):is(10)
    expect(1 / 0 - 1 / 0 ~= 1 / 0 - 1 / 0):is(true)
    expect(4611686018427387904 * 4):is(0)
end)

it('takes what is right and nothing else', function()
    local sim = Sim.new()
    local function take(name, ...) return sim:eval('{{resource}}', 'local name = ... return Take[name](select(2, ...))', name, ...) end
    expect(take('whole', 5.0, 1, 10)):is(5)
    expect(take('number', 0.5, 0, 1)):is(0.5)
    expect(take('text', '  Ann\\nLee ', 1, 10)):is('Ann Lee')
    expect(take('text', '\\255\\254', 1, 10)):is(nil)
    expect(take('key', 'water', { water = 1 })):is('water')
    expect(take('point', { x = 1.0, y = 2.0, z = 0 / 0 })):is(nil)
    expect(take('point', vector3(1.0, 2.0, 3.0))):equals(vector3(1.0, 2.0, 3.0))
    local price = { water = 5, bread = 8 }
    expect(take('cart', { { item = 'water', count = 5 }, { item = 'water', count = 2 } }, 10, price, 20)):equals({ water = 7 })
    expect(take('cart', { { item = 'water', count = 15 }, { item = 'water', count = 15 } }, 10, price, 20)):is(nil)
    expect(take('cart', {}, 10, price, 20)):is(nil)
    expect(take('cart', { [2] = { item = 'water', count = 1 } }, 10, price, 20)):is(nil)
    for _, value in ipairs({ 0 / 0, 1 / 0, -1 / 0, 0.5, -1, 0, 2 ^ 62, '5', true, {} }) do
        expect(take('whole', value, 1, 100)):is(nil)
        expect(take('cart', { { item = 'water', count = value } }, 10, price, 20)):is(nil)
    end
    expect(sim:eval('{{resource}}', 'return TakeMoney(...)', 'ann', 0 / 0)):is(false)
end)
"""


@needs("sim")
class HostileValues(Temp):
    def test_the_guide_holds_what_it_says(self):
        """Its functions, its handlers and its own spec, run together; and every claim about what a value does."""
        from test_guide_code import blocks

        rows = blocks("hostile-values")
        files = {f"{side}{i}.lua": code for i, side, code in rows if side}
        spec = next(code for _, side, code in rows if not side)
        path = self.resource("kiosk", {**files, "tests/values_spec.lua": spec, "tests/claims_spec.lua": CLAIMS.replace("{{resource}}", "kiosk")})
        self.assertEqual((3, 0), tuple(run("test", path, code=0)[k] for k in ("passed", "failed")))


CORE = """local people = {}
RegisterNetEvent('core:create', function(name)
    local source = source
    if type(name) ~= 'string' then return end
    people[source] = { name = name }
end)
RegisterNetEvent('core:work', function()
    if not people[source] then return end
    print('worked', people[source].name)
end)
RegisterCommand('gift', function(source)
    if people[source] then print('gift for', people[source].name) end
end, false)
exports('getCharacter', function(id) return people[id] end)
"""
ENTER = "for _, p in ipairs(players) do p:emit('core:create', 'Test') p:emit('core:work') end\nsim:advance(500)\nreturn function(p) return sim:export('core', 'getCharacter', p.id) end\n"


@needs("sim")
class Boot(Temp):
    def setUp(self):
        super().setUp()
        self.core = self.resource("core", {"server.lua": CORE})

    def test_says_what_did_not_run_and_the_way_there(self):
        r = run("boot", self.core, "--players", 2, "--seconds", 1, code=0)
        self.assertEqual({"joined": 2}, r["players"])
        self.assertEqual(("2 of 2", "1 of 1"), (r["not_run"]["server events"], r["not_run"]["server commands"]))
        self.assertIn("core:work (core)", r["not_run"]["names"]["server events"])
        self.assertEqual("fivemforge guide testing-hard-cases#a-boot-that-gets-past-the-character-screen", r["next"])
        self.assertTrue(run("guide", "testing-hard-cases#a-boot-that-gets-past-the-character-screen", code=0)["ok"], "the answer points at something")

    def test_a_setup_file_brings_the_players_in(self):
        enter = self.write("enter.lua", ENTER)
        r = run("boot", self.core, "--players", 2, "--seconds", 1, "--setup", enter, "--type", "gift", "--log", 20, code=0)
        self.assertEqual({"joined": 2, "with_a_character": 2}, r["players"])
        self.assertNotIn("not_run", r)
        self.assertNotIn("guide", r.get("next", ""), "nothing is left to read up on")
        self.assertIn("gift for", json.dumps(r), "a typed command runs as the player, after the setup")

    def test_a_setup_that_reaches_nobody_shows_it(self):
        enter = self.write("enter.lua", "return function(p) return sim:export('core', 'getCharacter', p.id) end\n")
        self.assertEqual({"joined": 1, "with_a_character": 0}, run("boot", self.core, "--seconds", 1, "--setup", enter, code=0)["players"])

    def test_mistakes_in_a_setup_file_are_errors_with_their_line(self):
        for text, said in (
            ("print(1)\nlocal x = nothing.there\n", "enter.lua:2"),
            ("print(1\n", "enter.lua:"),
            ("\nerror('the core refused')\n", "the core refused"),
            ("sim:export('core', 'noSuchExport')\n", "noSuchExport"),
        ):
            with self.subTest(text):
                r = run("boot", self.core, "--seconds", 1, "--setup", self.write("enter.lua", text), code=1)
                self.assertIn(said, json.dumps(r["errors"]))

    def test_encrypted_scripts_are_no_errors(self):
        path = self.resource("locked", {"server.lua": "print(1)\n", "server_open.lua": "print('open part')\n"})
        (path / "server.lua").write_bytes(b"FXAP\x01\x02\x03 nothing to read")
        r = run("boot", path, "--seconds", 1, "--log", 10, code=0)
        self.assertEqual(["locked"], r["encrypted"]["resources"])
        self.assertIn("open part", json.dumps(r["log"]))
        self.assertNotIn("encrypted", run("boot", self.core, "--seconds", 1, code=0))

    def test_two_pages_with_a_callback_of_one_name(self):
        """The one under test is meant; between two of those the spec has to say which, instead of getting either."""
        page = "RegisterNUICallback('create', function(_, cb) cb({ from = GetCurrentResourceName() }) end)\n"
        for name in ("one", "two"):
            self.resource(f"pages/{name}", {"client.lua": page}, "dependency 'two'" if name == "one" else "")
        spec = "it('asks', function()\n    local p = Sim.new():join('Ann')\n    expect(p:nui('create', {}).from):is('one')\n    expect(p:nui('create', {}, 'two').from):is('two')\nend)\n"
        self.write("pages/one/tests/page_spec.lua", spec)
        self.assertEqual(1, run("test", self.dir / "pages" / "one", "--lib", self.dir / "pages", code=0)["passed"])
        enter = self.write("enter.lua", "player:nui('create', {})\n")
        r = run("boot", self.dir / "pages", "--seconds", 1, "--setup", enter, code=1)
        self.assertIn('one, two registered the NUI callback "create": name one as the third argument', r["errors"][0]["message"])

    def test_wrong_use(self):
        r = run("boot", self.core, "--setup", self.dir / "gone.lua", code=2)
        self.assertIn("no such setup file", r["error"])
        self.assertIn("guide testing-hard-cases#", r["next"])
        self.assertIn("setup file", run("boot", self.core, "--seconds", 1, "--login", code=0)["note"])

    @needs("libs")
    def test_the_framework_template(self):
        run("new", "framework", "frontier", "--in", self.dir, code=0)
        path = next(p for p in self.dir.iterdir() if p.name.startswith("[") or p.name == "frontier")
        enter = self.write(
            "enter.lua",
            """for _, p in ipairs(players) do
    local _, id = p:callback('frontier:create', { firstName = 'Test', lastName = 'Player', birthDate = '1990-05-17', gender = 'female' })
    p:callback('frontier:select', id)
    p:emit('frontier:spawned')
end
sim:advance(1000)
return function(p) return sim:export('frontier', 'getCharacter', p.id) end
""",
        )
        before = run("boot", path, "--players", 2, "--seconds", 1, "--full", code=0)
        after = run("boot", path, "--players", 2, "--seconds", 1, "--full", "--setup", enter, code=0)
        self.assertEqual({"joined": 2, "with_a_character": 2}, after["players"])
        count = lambda r, what: int(r["not_run"][what].split()[0])  # noqa: E731
        self.assertLess(count(after, "server events"), count(before, "server events"))
        self.assertLess(count(after, "server callbacks"), count(before, "server callbacks"))

    @needs("libs", "qbcore")
    def test_a_genuine_framework(self):
        shop = self.resource(
            "shop",
            {
                "server.lua": "local QBCore = exports['qb-core']:GetCoreObject()\nRegisterCommand('cash', function(source)\n"
                "    local player = QBCore.Functions.GetPlayer(source)\n    if player then print('has', player.PlayerData.money.cash) end\nend, false)\n"
            },
            "dependency 'qb-core'",
        )
        before = run("boot", shop, "--seconds", 1, code=0)
        self.assertEqual({"joined": 1, "with_a_character": 0}, before["players"])
        self.assertIn("--login", before["next"])
        after = run("boot", shop, "--seconds", 1, "--login", "--type", "cash", "--log", 30, code=0)
        self.assertEqual({"joined": 1, "with_a_character": 1}, after["players"])
        self.assertNotIn("not_run", after)
        enter = self.write(
            "enter.lua",
            """for i, p in ipairs(players) do
    sim:eval('qb-core', "QBCore.Player.Login(...)", p.id, false, { cid = i, charinfo = { firstname = 'Test', lastname = 'Player' } })
end
sim:advance(1000)
return function(p) return sim:eval('qb-core', "return QBCore.Functions.GetPlayer(...) ~= nil", p.id) end
""",
        )
        self.assertEqual({"joined": 1, "with_a_character": 1}, run("boot", shop, "--seconds", 1, "--setup", enter, code=0)["players"])


if __name__ == "__main__":
    unittest.main()

"""What a large server nobody wrote the rules for has taught: correct work that was reported, and one cause that was told many times.

Every case has the form that is fine and the form that is not. The rules live in lint/, maps/, clothing/ and vehicles/.
"""
import io
import json
import os
import unittest
from unittest import mock

from support import Temp, run

from fivemforge import lint, rage
from fivemforge.lint import streams
from fivemforge.maps import meta
from fivemforge.resources import find_resources

MAP = "this_is_a_map 'yes'"
BENCH = "prop_bench_01a"


class Server(Temp):
    def rows(self, *rules: str) -> list[dict]:
        """Findings of these rules in everything written so far, as one server."""
        found = find_resources(self.dir)
        return [f for f in lint.run(found, found, root=self.dir).findings if not rules or f["rule"].startswith(rules)]

    def rules(self, *rules: str) -> list[str]:
        return [f["rule"] for f in self.rows(*rules)]


def ymap(name, rows, **values) -> str:
    """[(model, x, y, z)] as the XML of a ymap whose boxes fit."""
    entities = [meta.new("CEntityDef", archetypeName=m, guid=i, position=(float(x), float(y), float(z)), rotation=(0.0, 0.0, 0.0, 1.0),
                         lodDist=50.0, parentIndex=-1, lodLevel="LODTYPES_DEPTH_ORPHANHD") for i, (m, x, y, z) in enumerate(rows)]
    box = {"streamingExtentsMin": (-99.0,) * 3, "streamingExtentsMax": (99.0,) * 3, "entitiesExtentsMin": (-50.0,) * 3,
           "entitiesExtentsMax": (50.0,) * 3}
    return meta.to_xml(meta.new("CMapData", **{"name": name, "contentFlags": 1, "entities": entities, **box, **values}))


def ytyp(name, *models) -> str:
    return meta.to_xml(meta.new("CMapTypes", name=name, archetypes=[meta.new("CBaseArchetypeDef", name=m) for m in models]))


class Maps(Server):
    def test_a_renamed_map_is_a_note_and_capitals_are_no_other_name(self):
        exported = f"hash_{meta.joaat('Abc_Yard', lower=False):08X}"  # the exporter hashed the name as it was typed
        self.resource("yard", {"stream/Abc_Yard.ymap": ymap(exported, [(BENCH, 0, 0, 0)]),
                               "stream/abc_gate.ymap": ymap("abc_old", [(BENCH, 5, 0, 0)])}, MAP)
        rows = [(f["rule"], f["level"], f["file"]) for f in self.rows("YMAP-NAME", "MAP-NAME")]
        self.assertEqual([("YMAP-NAME", "info", "stream/abc_gate.ymap")], rows)

    def test_a_prop_sunk_below_the_map_does_not_stretch_its_box(self):
        self.resource("yard", {"stream/abc_yard.ymap": ymap("abc_yard", [(BENCH, 0, 0, 0), (BENCH, 9, 0, -975)])}, MAP)
        self.assertEqual([], self.rules("MAP-EXTENTS"))
        self.write("yard/stream/abc_yard.ymap", ymap("abc_yard", [(BENCH, 0, 0, 0), (BENCH, 400, 0, 0)]))
        self.assertEqual(["MAP-EXTENTS"], self.rules("MAP-EXTENTS"))

    def test_unknown_models_are_told_once_and_say_what_is_missing(self):
        self.resource("wood", {f"stream/abc_wood{i}.ymap": ymap(f"abc_wood{i}", [("abc_oak", 0, 0, 0), ("abc_oak", 4, 0, 0)]) for i in range(3)}, MAP)
        rows = self.rows("MAP-MODEL")
        self.assertEqual(1, len(rows), rows)
        self.assertIn("abc_oak is neither in the game nor on this server, placed 6 times in 3 files", rows[0]["message"])
        self.write("wood/stream/abc_oak.ydr", "RSC7")
        rows = self.rows("MAP-MODEL")
        self.assertEqual(1, len(rows), rows)
        self.assertIn("abc_oak is streamed here, but no ytyp defines it", rows[0]["message"])
        self.write("wood/stream/abc_wood.ytyp", ytyp("abc_wood", "abc_oak"))
        self.assertEqual([], self.rules("MAP-MODEL"))

    def test_an_entity_without_a_model_name_is_no_unknown_model(self):
        self.resource("wood", {"stream/abc_wood.ymap": ymap("abc_wood", [("", 0, 0, 0)])}, MAP)
        self.assertEqual([], self.rules("MAP-MODEL"))

    def test_a_game_map_with_a_newer_copy(self):
        """vb_38 and hei_vb_38 are both in the game. FiveM shows a streamed vb_38 beside hei_vb_38, unless that is streamed too."""
        self.resource("pier", {f"stream/{n}.ymap": ymap(n, [(BENCH, 0, 0, 0)]) for n in ("vb_38", "vb_30")}, MAP)
        rows = self.rows("MAP-TWIN")
        self.assertEqual(1, len(rows), rows)
        self.assertIn("2 maps (vb_30.ymap, vb_38.ymap)", rows[0]["message"])
        for n in ("hei_vb_38", "hei_vb_30"):
            self.write(f"pier/stream/{n}.ymap", ymap(n, [(BENCH, 0, 0, 0)]))
        self.assertEqual([], self.rules("MAP-TWIN"))

    def test_parts_of_one_building_share_an_origin(self):
        def part(name, x=0):
            here = meta.new("CMloInstanceDef", archetypeName=f"{name}_mlo", position=(float(x), 0.0, 0.0), rotation=(0.0, 0.0, 0.0, 1.0), parentIndex=-1,
                            lodDist=50.0, lodLevel="LODTYPES_DEPTH_ORPHANHD")
            return ymap(name, [], contentFlags=9, entities=[here])
        self.resource("hall", {"stream/abc_hall.ymap": part("abc_hall"), "stream/abc_lift.ymap": part("abc_lift")}, MAP)
        self.assertEqual([], self.rules("MAP-CONFLICT"))
        self.resource("club", {"stream/xyz_club.ymap": part("xyz_club", 1)}, MAP)
        rows = self.rows("MAP-CONFLICT")
        self.assertTrue(rows and all("club/" in f["message"] or f["resource"] == "club" for f in rows), rows)

    def test_many_maps_edited_by_the_same_two_resources_are_one_conflict(self):
        names = ("vb_38", "vb_30", "vb_31")
        for i, who in enumerate(("pier", "beach")):
            self.resource(who, {f"stream/hei_{n}.ymap": ymap(f"hei_{n}", [(BENCH, i, 0, 0)]) for n in names}, MAP)
        rows = [f for f in self.rows("MAP-CONFLICT") if "edited" in f["message"]]
        self.assertEqual(1, len(rows), rows)
        for word in (*names, "beach", "pier"):
            self.assertIn(word, rows[0]["message"] + rows[0]["resource"])


class Manifest(Server):
    def test_a_ytyp_is_asked_for_by_its_name(self):
        """The client takes the name out of a DLC_ITYP_REQUEST and drops the folder: a ytyp of the game, or one in a deeper folder, is found."""
        lines = "data_file 'DLC_ITYP_REQUEST' '%s'"
        self.resource("yard", {"stream/props/abc_yard.ytyp": ytyp("abc_yard", "abc_lamp")},
                      "\n".join([MAP, lines % "stream/abc_yard.ytyp", lines % "v_int_63.ytyp"]))
        self.assertEqual([], self.rules("MANIFEST-FILE"))
        self.resource("lot", {"stream/abc_lot.ytyp": ytyp("abc_lot", "abc_sign")},
                      "\n".join([MAP, lines % "stream/abc_lot.ytyp", lines % "stream/abc_gone.ytyp"]))
        rows = self.rows("MANIFEST-FILE")
        self.assertEqual(["abc_gone.ytyp"], [f["message"].split("'")[3].split("/")[-1] for f in rows], rows)

    def test_a_missing_file_is_told_once(self):
        self.resource("menu", {"client.lua": "print(1)"}, "ui_page 'web/index.html'\nfiles { 'web/index.html', 'web/app.js' }")
        rows = self.rows("MANIFEST-FILE")
        self.assertEqual(2, len(rows), rows)
        self.assertIn("file and ui_page 'web/index.html' does not exist", [f["message"] for f in rows])

    def test_a_template_line_that_asks_for_nothing_is_a_note(self):
        self.resource("yard", {"stream/abc_yard.ymap": ymap("abc_yard", [(BENCH, 0, 0, 0)])},
                      f"{MAP}\nfiles {{ 'stream/**/*.ydd' }}\ndata_file 'DLC_ITYP_REQUEST' 'stream/**.ytyp'")
        self.assertEqual({"info"}, {f["level"] for f in self.rows("MANIFEST-GLOB")})
        self.resource("menu", {"client.lua": "print(1)", "data/readings.json": "{}"}, "files { 'data/*.jsn' }")
        self.assertIn("warning", {f["level"] for f in self.rows("MANIFEST-GLOB") if f["resource"] == "menu"})

    def test_an_old_manifest_matters_where_code_runs(self):
        old = "resource_manifest_version '44febabe-d386-4d18-afbe-5e627f4af937'\n"
        self.write("wood/__resource.lua", f"{old}{MAP}\n")
        self.write("wood/stream/abc_wood.ymap", ymap("abc_wood", [(BENCH, 0, 0, 0)]))
        self.write("menu/__resource.lua", f"{old}client_script 'client.lua'\n")
        self.write("menu/client.lua", "print(1)")
        got = {f["resource"]: f["level"] for f in self.rows("MANIFEST-STALE") if "__resource.lua" in f["message"]}
        self.assertEqual({"wood": "info", "menu": "warning"}, got)


class Scripts(Server):
    def of(self, text: str, *rules: str, client: str = "", more: str = "") -> list[dict]:
        """Findings of these rules in one resource with this server script."""
        self.turn = getattr(self, "turn", 0) + 1
        root = self.resource(f"case{self.turn}/shed", {"server.lua": text, **({"client.lua": client} if client else {})}, more)
        return [f for f in lint.run(find_resources(root)).findings if f["rule"] in rules]

    def one(self, text: str, rule: str, *words: str, **files) -> dict:
        rows = self.of(text, rule, **files)
        self.assertEqual(1, len(rows), rows)
        for w in words:
            self.assertIn(w, rows[0]["message"] + " | " + rows[0].get("fix", ""))
        return rows[0]

    def test_names_the_scheduler_gives_a_server(self):
        self.assertEqual([], self.of("print(GetPlayerEP(1))\nRconPrint('x')\nRconLog({})", "UNKNOWN-GLOBAL"))
        self.one("print(GetPlayerEQ(1))", "UNKNOWN-GLOBAL", "GetPlayerEQ")

    def test_a_resource_for_both_games_calls_natives_of_redm(self):
        """The forge knows the natives of FiveM: in a resource that also runs on RedM an unknown one is no error."""
        code = "if IsDuplicityVersion() then PromptRegisterBegin() CreateVarString(10) end\nlocal n = helpr.x"
        rows = self.of(code, "UNKNOWN-GLOBAL", more="game 'rdr3'")
        self.assertEqual([("error", True), ("info", False)], sorted((r["level"], "helpr" in r["message"]) for r in rows))
        self.assertEqual({"error"}, {r["level"] for r in self.of(code, "UNKNOWN-GLOBAL")})

    def test_a_lent_thing_is_taken_back_first(self):
        """Taking back what an earlier round lent is no payment for the next one."""
        text = """local lent = {}
local function %s(src)
    exports.ox_inventory:RemoveItem(src, lent[src], 1)
    lent[src] = nil
end
RegisterNetEvent('range:begin', function()
    local src = source
    if lent[src] then %s(src) end
    lent[src] = 'WEAPON_PISTOL'
    exports.ox_inventory:AddItem(src, 'WEAPON_PISTOL', 1)
end)"""
        for name in ("takeLentWeapon", "RemoveTemporaryWeapon"):
            self.assertEqual([], self.of(text % ((name,) * 2), "PAY-UNCHECKED"))
        self.one(text % (("takeTicket",) * 2), "PAY-UNCHECKED", "exports.ox_inventory:RemoveItem")

    def test_the_fix_of_a_payment_keeps_the_rest_of_the_function(self):
        self.one("""local ESX = exports.es_extended:getSharedObject()
RegisterNetEvent('fine:pay', function()
    local xPlayer = ESX.GetPlayerFromId(source)
    exports.ox_inventory:RemoveItem(source, 'ticket', 1)
    exports.ox_inventory:AddItem(source, 'receipt', 1)
end)""", "PAY-UNCHECKED", "if exports.ox_inventory:RemoveItem(...) then exports.ox_inventory:AddItem(...) end")

    def test_a_number_as_text_is_no_place_between_two_numbers(self):
        text = """local rights = {}
RegisterNetEvent('club:rights', function(rank, what)
    rank = tonumber(rank)
    if not rank or rank < 0 or rank > 9 then return end
    local key = %s
    rights[key] = what == 1
end)"""
        self.assertEqual([], self.of(text % "tostring(rank)", "CLIENT-FRACTION"))
        fix = self.one(text % "rank", "CLIENT-FRACTION", "if rank and rank % 1 ~= 0 then return end")["fix"]
        self.assertEqual([], self.of((text % "rank").replace("    local key", f"    {fix}\n    local key"), "CLIENT-FRACTION"))

    def test_the_fix_for_nan_changes_nothing_else(self):
        text = """local wallet = {}
local function take(src, amount)
    if (wallet[src] or 0) < amount then return false end
    wallet[src] = wallet[src] - amount
    return true
end
RegisterNetEvent('kiosk:pay', function(amount)
    amount = tonumber(amount) or 0
    if amount <= 0 then return end
    take(source, amount)
end)"""
        self.one(text, "CLIENT-NAN", "if amount ~= amount then return false end")
        self.assertEqual([], self.of(text.replace("    if (wallet", "    if amount ~= amount then return false end\n    if (wallet"), "CLIENT-NAN"))

    def test_a_number_inside_a_list_is_named_as_lua(self):
        row = self.one("""RegisterNetEvent('stall:order', function(cart)
    for _, line in ipairs(cart.lines) do
        for _ = 1, line.count do print(line.item) end
    end
end)""", "CLIENT-LOOP", "`cart.lines[].count`")
        self.assertNotIn("[]", row["fix"])
        self.assertIn("count > 100", row["fix"])

    def test_registrations_in_a_loop_are_no_series_of_payments(self):
        text = """local snacks = { 'bun', 'cake' }
for _, name in ipairs(snacks) do
    exports.qbx_core:CreateUseableItem(name, function(src)
        if not exports.ox_inventory:RemoveItem(src, name, 1) then return end
        print('eaten')
    end)
end"""
        self.assertEqual([], self.of(text, "TAKE-HALF"))
        self.one("""local parts = { 'wheel', 'door' }
local function inv() return exports.ox_inventory end
RegisterNetEvent('shed:build', function()
    local src = source
    for _, name in ipairs(parts) do
        if not inv():RemoveItem(src, name, 1) then return end
    end
end)""", "TAKE-HALF", "inv():RemoveItem")

    def test_the_keys_of_a_table_of_the_server_may_stand_in_sql(self):
        text = """local gates = {}
MySQL.query('SELECT id, kind FROM gates', {}, function(rows) for _, r in ipairs(rows) do gates[r.id] = r end end)
RegisterCommand('cleargates', function(_, args)
    local ids = {}
    for %s do ids[#ids + 1] = id end
    MySQL.query(('DELETE FROM gates WHERE id IN (%%s)'):format(table.concat(ids, ',')))
end, true)"""
        self.assertEqual([], self.of(text % "id in pairs(gates)", "SQL-CONCAT"))
        self.one(text % "_, id in ipairs(args)", "SQL-CONCAT", "`id`")

    def test_a_state_a_player_gains_nothing_from_is_a_note(self):
        client = "LocalPlayer.state:set('ready', true, true)"
        text = "RegisterNetEvent('gate:go', function()\n    local src = source\n    if Player(src).state.ready then %s end\nend)"
        self.assertEqual("info", self.one(text % "print('go')", "STATE-TRUST", client=client)["level"])
        self.assertEqual("warning", self.one(text % "exports.ox_inventory:AddItem(src, 'gold', 1)", "STATE-TRUST", "AddItem", client=client)["level"])

    def test_a_fixed_part_limits_which_event_is_sent(self):
        text = "RegisterNetEvent('zone:tell', function(name)\n    TriggerClientEvent(%sname, -1)\nend)"
        self.assertEqual("error", self.one(text % "", "CLIENT-EVENT")["level"])
        self.assertEqual("warning", self.one(text % "'zone:on:' .. ", "CLIENT-EVENT", "'zone:on:'")["level"])

    def test_two_cores_in_one_condition_have_no_order(self):
        text = "local %s\nprint(core)"
        both = "core = 'none'\nif GetResourceState('qb-core') == 'started' or GetResourceState('qbx_core') == 'started' then core = 'qb' end"
        first = "core = GetResourceState('qb-core') == 'started' and 'qb'\nif GetResourceState('qbx_core') == 'started' then core = 'qbx' end"
        self.assertEqual([], self.of(text % both, "FW-ORDER"))
        self.one(text % first, "FW-ORDER")

    def test_the_fix_of_and_or_is_the_code_to_write(self):
        self.one("local busy = GetGameTimer() > 5\nlocal hint = busy and nil or 'press E'\nprint(hint)", "AND-OR",
                 "local hint = not busy and 'press E' or nil".split("= ")[1])

    def test_a_state_in_the_name_of_a_trunk(self):
        """Only the state that makes the text is named, not every state the function reads."""
        row = self.one("""local function tagOf(van) return Entity(van).state.tag end
RegisterNetEvent('van:open', function(net)
    local van = NetworkGetEntityFromNetworkId(net)
    if Entity(van).state.locked then return end
    local tag = tagOf(van)
    exports.ox_inventory:forceOpenInventory(source, 'stash', 'trunk:' .. tag)
end)""", "CLIENT-PLATE", "`tag`")
        self.assertNotIn("`locked`", row["message"])

    def test_log_lines_of_the_game_in_a_loading_screen(self):
        page = """<p></p><script>
const handlers = { %s(data) { document.querySelector('p').innerHTML = data.message + '..'; } };
window.addEventListener('message', e => (handlers[e.data.eventName] || function() {})(e.data));
</script>"""
        for i, (name, want) in enumerate((("onLogLine", []), ("news", ["NUI-HTML"]))):
            root = self.resource(f"p{i}/load", {"index.html": page % name}, "files { 'index.html' }\nloadscreen 'index.html'")
            self.assertEqual(want, [f["rule"] for f in lint.run(find_resources(root)).findings if f["rule"] == "NUI-HTML"], name)

    def test_a_text_made_safe_before_it_is_written(self):
        page = """<p></p><script>
const escapeHtml = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
window.addEventListener('message', ({ data }) => {
    let { message } = data;
    %s
    document.querySelector('p').innerHTML = message;
});
</script>"""
        for i, (line, want) in enumerate((("message = escapeHtml(message);", []), ("if (data.safe) message = escapeHtml(message);", ["NUI-HTML"]),
                                          ("message = message + '!';", ["NUI-HTML"]))):
            root = self.resource(f"q{i}/bar", {"index.html": page % line}, "files { 'index.html' }\nui_page 'index.html'")
            self.assertEqual(want, [f["rule"] for f in lint.run(find_resources(root)).findings if f["rule"] == "NUI-HTML"], line)

    def test_an_event_told_to_both_sides(self):
        """The same name for the listeners here and for the server: the second line does what the first cannot."""
        server = "RegisterNetEvent('shed:open', function() print(source) end)"
        self.assertEqual([], self.of(server, "EVENT-SIDE", client="TriggerEvent('shed:open')\nTriggerServerEvent('shed:open')"))
        self.one(server, "EVENT-SIDE", "TriggerServerEvent('shed:open', ...)", client="TriggerEvent('shed:open')")

    def test_questions_of_a_core_of_ones_own(self):
        """A project names its own functions to ask and to answer; then a question nobody answers is found like an event nobody hears"""
        def case(asked, answered, more=""):
            self.write(".fivemforge.json", json.dumps({"questions": {"Core.Ask": ["Core.Answer", "Core.Open"]}}))
            return self.of(f"Core.Answer('{answered}', {{}}, function() return true end)\n{more}", "EVENT-UNHANDLED", client=f"RegisterCommand('x', function() print(Core.Ask('{asked}', 1)) end)")
        self.assertEqual([], case("weapon:reload", "weapon:reload"))
        self.assertEqual([], case("shed:weapon:reload", "weapon:reload"))
        self.assertEqual([], case("weapon:reload", "other", "for _, x in ipairs(List) do Core.Answer('weapon:' .. x, {}, print) end"))
        self.assertEqual([], case("weapon:reload", "other", "Core.Open('weapon:reload', print)"))
        lost = case("weapon:reload", "weapon:relod")
        self.assertEqual(["error"], [f["level"] for f in lost])
        self.assertIn("nothing on the server answers 'weapon:reload', did you mean 'weapon:relod'?", lost[0]["message"])
        self.assertIn("the player waits", case("weapon:reload", "bench:list")[0]["message"])
        self.write(".fivemforge.json", "{}")
        self.assertEqual([], self.of("print(1)", "EVENT-UNHANDLED", client="print(Core.Ask('weapon:reload', 1))"))

    def test_source_after_a_wait_names_the_line_in_the_handler(self):
        row = self.one("""local function load(id)
    -- the wait is in here

    return MySQL.query.await('SELECT id FROM sheds WHERE id = ?', { id })
end
RegisterNetEvent('shed:load', function(id)
    local rows = load(id)
    print(source, #rows)
end)""", "SOURCE-LATE", "line 7")
        self.assertEqual(8, row["line"])

    def test_the_id_of_a_row_in_a_counted_loop(self):
        text = """RegisterCommand('sheds', function()
    local rows, ids = MySQL.query.await('SELECT id FROM sheds'), {}
    for i = 1, #rows do
        local row = rows[i]
        ids[#ids + 1] = row.%s
    end
    MySQL.query(('DELETE FROM sheds WHERE id IN (%%s)'):format(table.concat(ids, ', ')))
end, true)"""
        self.assertEqual([], self.of(text % "id", "SQL-CONCAT"))
        self.one(text % "label", "SQL-CONCAT", "row.label")

    def test_a_client_text_in_sql_is_told_once(self):
        text = """RegisterNetEvent('shed:find', function(place)
    MySQL.query('SELECT id FROM sheds WHERE place = ' .. place)
end)"""
        self.assertEqual(["CLIENT-SQL"], [f["rule"] for f in self.of(text, "CLIENT-SQL", "SQL-CONCAT")])

    def test_a_transaction_of_parameterised_statements_is_no_client_sql(self):
        """MySQL.transaction.await takes a list of { query, values }; the client's values are bound by ? there too."""
        text = """RegisterNetEvent('appearance:save', function(data)
    local encoded = json.encode(data)
    local stmt = { query = 'UPDATE players SET appearance = ? WHERE citizenid = ?', values = { encoded, data.citizenid } }
    MySQL.transaction.await({
        stmt,
        { query = 'INSERT INTO appearance_log (citizenid, data) VALUES (?, ?)', values = { data.citizenid, encoded } },
    })
end)"""
        self.assertEqual([], self.of(text, "CLIENT-SQL", "SQL-CONCAT"))
        unsafe = """RegisterNetEvent('appearance:save', function(data)
    MySQL.transaction.await({
        { query = 'UPDATE players SET appearance = ' .. data.appearance .. ' WHERE citizenid = ?', values = { data.citizenid } },
    })
end)"""
        self.assertEqual(["CLIENT-SQL"], [f["rule"] for f in self.of(unsafe, "CLIENT-SQL", "SQL-CONCAT")])
        unsafe = """RegisterNetEvent('appearance:save', function(data)
    MySQL.transaction.await({
        { query = ('INSERT INTO log (data) VALUES (%s)'):format(data.appearance), values = {} },
    })
end)"""
        self.assertEqual(["CLIENT-SQL"], [f["rule"] for f in self.of(unsafe, "CLIENT-SQL", "SQL-CONCAT")])

    def test_sql_pasted_inside_a_transaction_is_told(self):
        text = """RegisterNetEvent('sheds:drop', function()
    local ids = { 5, 6 }
    MySQL.transaction.await({
        { query = 'DELETE FROM sheds WHERE id = ' .. ids[1], values = {} },
    })
end)"""
        self.assertEqual(["SQL-CONCAT"], [f["rule"] for f in self.of(text, "SQL-CONCAT")])

    def test_a_fix_for_a_command_argument_is_lua(self):
        """And it counts with text: what somebody types after a command is never a number."""
        self.one("RegisterCommand('tip', function(src, args) exports.ox_inventory:AddItem(src, 'cash', tonumber(args[1])) end)", "CLIENT-AMOUNT",
                 "local n = tonumber(args[1]) if math.type(n) ~= 'integer' or n < 1 or n > 10 then return end")

    def test_a_function_of_the_other_framework_gets_its_own_counterpart(self):
        """A name that only looks alike does another job."""
        head = "local QBCore = exports['qb-core']:GetCoreObject()\n"
        self.one(head + "print(QBCore.GetPlayerFromId(1))", "FW-MISSING", "QBCore.Functions.GetPlayer(")
        self.one(head + "print(QBCore.Functions.GetPlayr(1))", "FW-MISSING", "QBCore.Functions.GetPlayer(")

    def test_a_function_handed_to_the_scheduler_as_it_is(self):
        self.one("local function shut(keep, door) print(keep, door) end\nSetTimeout(500, shut)", "THREAD-ARGS",
                 "the scheduler calls shut with a number of its own as `keep`, and nil for door")

    def test_a_lost_value_nobody_reads_is_a_note(self):
        text = "exports('Look', function(id)\n    if not id then return nil, 'no id' end\n    return id\nend)"
        self.assertEqual("info", self.one(text, "EXPORT-NIL")["level"])

    START = """local tours, crews = {}, {}
RegisterNetEvent('tour:start', function()
    local src = source
    if %s then return end
    local bus = CreateVehicle(`bus`, 0.0, 0.0, 0.0, 0.0, true, true)
    while not DoesEntityExist(bus) do Wait(0) end
    %s
end)
RegisterNetEvent('tour:stop', function() tours[source] = nil end)"""

    def test_a_start_that_marks_the_whole_crew_after_the_wait(self):
        """Who asks is one of the crew, so the mark in the loop is the one the question looks at."""
        mark = "for _, member in ipairs(crews[src] or { src }) do tours[member] = { bus = bus } end"
        self.one(self.START % ("tours[src]", mark), "WAIT-TWICE", "`tours[src]` was asked for in line 4, then line 6 waits",
                 "before line 6: if starting[src] then return end")
        early = "tours[src] then return end\n    tours[src] = true\n    if not crews[src]"
        self.assertEqual([], self.of(self.START % (early, mark), "WAIT-TWICE"))
        self.assertEqual([], self.of("local stock = {}\nCreateThread(function()\n    local rows = MySQL.query.await('SELECT id FROM stock')\n"
                                     "    for _, id in ipairs(rows) do stock[id] = true end\nend)", "WAIT-TWICE"))

    def test_a_plain_mark_is_set_before_the_wait(self):
        self.one(self.START % ("tours[src]", "tours[src] = true"), "WAIT-TWICE", "set tours[src] = true before line 6")

    def test_a_question_that_looks_into_what_it_asks_for(self):
        self.one(self.START % ("tours[src] and DoesEntityExist(tours[src].bus)", "tours[src] = { bus = bus }"), "WAIT-TWICE", "tours[src]")
        for other in ("IsPlayerAceAllowed(src, 'one')", "tours[src].full"):  # the first asks something else, the second lets a tour begin again
            self.assertEqual([], self.of(self.START % (f"tours[src] and {other}", "tours[src] = { bus = bus }"), "WAIT-TWICE"))

    def test_a_table_kept_with_or_is_looked_at_again(self):
        text = """local seen = {}
local function known(id, plate)
    if seen[id] then return seen[id][plate] end
    local row = MySQL.single.await('SELECT id FROM cars WHERE id = ? AND plate = ?', { id, plate })
    seen[id] = %s
    seen[id][plate] = row ~= nil
end
AddEventHandler('car:look', known)"""
        self.assertEqual([], self.of(text % "seen[id] or {}", "WAIT-TWICE"))
        self.one(text % "{}", "WAIT-TWICE", "`seen[id]`")

    def test_a_choice_between_false_and_nil(self):
        self.one("local row = { shown = GetGameTimer() > 5 }\nprint(row.shown == false and false or nil)", "AND-OR", "always")
        self.assertEqual([], self.of("local row = { shown = GetGameTimer() > 5 }\nprint(row.shown and row.name or nil)", "AND-OR"))


class Files(Server):
    def test_a_file_head_is_all_that_is_read_of_a_file(self):
        """Python 3.14 fills a buffer of 128 KiB for the first byte: gigabytes for the 28,000 files of a clothing server."""
        big, read = self.dir / "big.ytd", []

        class Counted(io.FileIO):
            def read(self, size=-1):
                read.append(len(data := super().read(size)))
                return data

            def readinto(self, buffer):
                read.append(n := super().readinto(buffer))
                return n

        def counted(path, mode="r", buffering=-1):
            raw = Counted(path, mode.replace("b", ""))
            return raw if buffering == 0 else io.BufferedReader(raw, 1 << 17)

        big.write_bytes(b"RSC7" + (13).to_bytes(4, "little") + bytes(1 << 20))
        with mock.patch("builtins.open", counted):
            self.assertEqual("ytd", rage.header(big)["kind"])
        self.assertLess(sum(read), 5000)

    def test_a_small_folder_leaves_what_is_known_of_a_large_one(self):
        """Reading the heads of 30,000 files takes minutes on a slow disk; checking one resource in between must not throw that away."""
        store = self.dir / "home" / "cache" / "streams.json"
        store.parent.mkdir(parents=True)
        rows = {f"large/{i}.ydd": [1, 1, "RSC7", 165, 0, 0, [], None] for i in range(30_000)}
        store.write_text(json.dumps({"format": streams.ROWS, "files": rows}), encoding="utf-8")
        new = self.dir / "bench.ydr"
        new.write_bytes(b"RSC7" + bytes(12))
        with mock.patch.dict(os.environ, FIVEM_FORGE_HOME=str(self.dir / "home")):
            streams.read([new])
        self.assertEqual({*rows, str(new)}, set(json.loads(store.read_text(encoding="utf-8"))["files"]))

    def test_a_cache_somebody_has_open_costs_only_time(self):
        store = self.dir / "home" / "cache" / "streams.json"
        store.parent.mkdir(parents=True)
        store.write_text("{}", encoding="utf-8")
        new = self.dir / "bench.ydr"
        new.write_bytes(b"RSC7" + bytes(12))
        with mock.patch.dict(os.environ, FIVEM_FORGE_HOME=str(self.dir / "home")), \
                mock.patch.object(streams, "load_json", side_effect=PermissionError(13, "Permission denied")):
            self.assertEqual([new], list(streams.read([new])))
        store.write_text('{"format": 2, "fil', encoding="utf-8")  # broke off
        with mock.patch.dict(os.environ, FIVEM_FORGE_HOME=str(self.dir / "home")):
            self.assertEqual([new], list(streams.read([new])))

    def test_a_file_the_manifest_asks_for_may_lie_in_stream(self):
        self.resource("noise", {"stream/audio/abc_game.dat151.rel": "x", "stream/notes.rar": "x"},
                      "files { 'stream/audio/abc_game.dat151.rel' }\ndata_file 'AUDIO_GAMEDATA' 'stream/audio/abc_game.dat'")
        rows = self.rows("STREAM-FILE")
        self.assertEqual([("stream/notes.rar", "info")], [(f["file"], f["level"]) for f in rows], rows)

    def test_one_cause_in_many_files_is_one_line(self):
        double = {f"stream/{side}/abc_{n}.ydr": "RSC7" for side in "ab" for n in range(5)}
        res = self.resource("wood", double, "files { " + ", ".join(f"'web/page{i}.html'" for i in range(4)) + " }")
        out = run("check", res, "--rule", "STREAM-DUPLICATE", "--rule", "MANIFEST-FILE", code=1)
        rows = {f["rule"]: f for f in out["findings"]}
        self.assertEqual((9, 2), (out["errors"], len(out["findings"])), out["findings"])
        self.assertEqual((5, 4), (rows["STREAM-DUPLICATE"]["count"], rows["MANIFEST-FILE"]["count"]))
        self.assertIn("the same name as stream/a/abc_0.ydr", rows["STREAM-DUPLICATE"]["message"])
        self.assertIn("web/page1.html", " ".join(rows["MANIFEST-FILE"]["also"]))
        self.assertEqual(9, len(run("check", res, "--rule", "STREAM-DUPLICATE", "--rule", "MANIFEST-FILE", "--full", code=1)["findings"]))

    def test_a_font_the_wrong_length_for_its_header_is_named(self):
        self.resource("icons", {"web/icons.woff2": "?"}, "files { 'web/icons.woff2' }")
        font = self.dir / "icons/web/icons.woff2"
        font.write_bytes(b"wOF2" + bytes(4) + (40).to_bytes(4, "big") + bytes(28))
        self.assertEqual([], self.rows("FONT-WOFF2"))
        font.write_bytes(font.read_bytes()[:-2])
        rows = self.rows("FONT-WOFF2")
        self.assertEqual(1, len(rows))
        self.assertEqual("error", rows[0]["level"])
        self.assertIn("says 40 bytes", rows[0]["message"])
        self.assertIn("38 (2 bytes short)", rows[0]["message"])
        font.write_bytes(b"not a font")
        self.assertIn("no WOFF2 header", self.rows("FONT-WOFF2")[0]["message"])

    def test_different_faults_of_a_script_stay_apart(self):
        res = self.resource("menu", {"server.lua": "".join(f"print(Missing{x}.a)\n" for x in "ABCD")})
        self.assertEqual(4, len(run("check", res, "--rule", "UNKNOWN-GLOBAL", code=1)["findings"]))


if __name__ == "__main__":
    unittest.main()

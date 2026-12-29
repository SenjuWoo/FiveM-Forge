"""Rules about values a client sends (lint/values.py and its neighbours): each with the bad form and correct forms that must stay silent."""
import shutil
import unittest

from support import FIXTURES, Temp, needs, run

from fivemforge import lint
from fivemforge.flow import Code
from fivemforge.resources import find_resources
from fivemforge.surface import ways

KIT = FIXTURES / "values"
MINE = {"CLIENT-NAN", "CLIENT-WRAP", "CLIENT-LOOP", "CLIENT-PRICE", "CLIENT-ROW", "CLIENT-FRACTION", "CLIENT-CART", "CLIENT-KEY", "CLIENT-SPOT",
        "CLIENT-SAVED", "CLIENT-PLATE", "WAIT-TWICE", "STASH-OWNER"}
WALLET = "local wallet, prices = {}, { bun = 4, cake = 9 }\n"
GIVE = "local function give(src, item, n) exports.ox_inventory:AddItem(src, item, n) end\n"
SQL = "server_script '@oxmysql/lib/MySQL.lua'"


class Case(Temp):
    def found(self, text: str, manifest: str = SQL) -> list[dict]:
        path = self.resource("sample", {"server.lua": text}, manifest)
        return [f for f in lint.run(find_resources(path)).findings if f["rule"] in MINE]

    def says(self, text: str, manifest: str = SQL) -> list[str]:
        return [f["rule"] for f in self.found(text, manifest)]

    def one(self, rule: str, text: str, level: str, line: int = 0, *words: str) -> dict:
        """Exactly this finding, and it says these words."""
        rows = self.found(text)
        self.assertEqual([(rule, level)], [(f["rule"], f["level"]) for f in rows], rows)
        if line:
            self.assertEqual(line, rows[0]["line"], rows)
        for w in words:
            self.assertIn(w, rows[0]["message"] + " " + rows[0].get("fix", ""))
        return rows[0]

    def clean(self, *texts: str) -> None:
        for text in texts:
            with self.subTest(text):
                self.assertEqual([], self.found(text))


class Nan(Case):
    PIGGY = WALLET + """RegisterNetEvent('piggy:put', function(amount)
    local src = source
    amount = math.floor(tonumber(amount) or 0)
    %s
    if wallet[src] < amount then return end
    wallet[src] = wallet[src] - amount
end)"""

    def test_range_checks_let_it_through(self):
        self.one("CLIENT-NAN", self.PIGGY % "if amount <= 0 or amount > 5000 then return end", "error", 7, "`amount`", "piggy:put", "if amount ~= amount")

    def test_checks_that_stop_it(self):
        self.clean(*[self.PIGGY % x for x in (
            "if amount ~= amount or amount <= 0 or amount > 5000 then return end",
            "if math.type(amount) ~= 'integer' or amount < 1 or amount > 5000 then return end",
            "if not (amount >= 1 and amount <= 5000) then return end",
            "amount = math.max(1, math.min(amount, 5000))")])
        self.clean(WALLET + """RegisterNetEvent('piggy:put', function(amount)
    amount = math.tointeger(amount)
    if not amount or amount < 1 or wallet[source] < amount then return end
    wallet[source] = wallet[source] - amount
end)""")

    def test_text_cannot_be_nan(self):
        """What is typed into the chat arrives as text, and tonumber('nan') is nil."""
        self.clean(WALLET + """RegisterCommand('tip', function(source, args)
    local amount = tonumber(args[1]) or 0
    if amount <= 0 or amount > 100 or wallet[source] < amount then return end
    wallet[source] = wallet[source] - amount
end, false)""")

    def test_a_distance_to_a_place_of_the_client(self):
        text = """local wallet, start = {}, {}
RegisterNetEvent('ride:done', function(dest)
    local src = source
    local metres = #(dest - start[src])
    %s
    start[src] = nil
    wallet[src] = wallet[src] + metres * 2
end)"""
        self.one("CLIENT-SPOT", text % "if metres > 3000 then return end", "warning", 7, "`dest`", "NaN")
        self.assertNotIn("NaN", self.one("CLIENT-SPOT", text % "if not (metres <= 3000) then return end", "warning")["message"])

    def test_one_finding_at_the_function_all_ways_share(self):
        text = WALLET + """local function charge(src, amount)
    if amount <= 0 or wallet[src] < amount then return false end
    wallet[src] = wallet[src] - amount
    return true
end
RegisterNetEvent('fair:ride', function(n) charge(source, math.floor(tonumber(n) or 0)) end)
RegisterNetEvent('fair:swing', function(n) charge(source, tonumber(n) or 0) end)
RegisterNetEvent('fair:wheel', function() charge(source, 5) end)"""
        f = self.one("CLIENT-NAN", text, "error", 2, "fair:ride", "fair:swing")
        self.assertNotIn("fair:wheel", f["message"])

    def test_one_finding_for_a_whole_server(self):
        rows = [f for f in lint.run(find_resources(KIT)).findings if f["rule"] == "CLIENT-NAN"]
        self.assertEqual([("purse", "server/purse.lua")], [(f["resource"], f["file"]) for f in rows], rows)
        for way in ("bakery:buy", "florist:tip"):
            self.assertIn(way, rows[0]["message"])
        self.assertNotIn("florist:rent", rows[0]["message"])  # it checks before it asks for the money

    def test_a_place_in_a_resource_nobody_asked_for(self):
        """`check` on one resource: what its value does in the export of a neighbour is said at the call."""
        self.resource("depot", {"server.lua": """local shelf = { bun = { count = 20 } }
exports('take', function(item, n)
    local row = shelf[item]
    if not row or n <= 0 or n > row.count then return false end
    row.count = row.count - n
    return true
end)"""})
        self.resource("till", {"server.lua": """RegisterNetEvent('till:buy', function(item, n)
    if type(item) ~= 'string' then return end
    exports.depot:take(item, n)
end)"""}, "dependency 'depot'")
        every = find_resources(self.dir)
        till = [r for r in every if r.name == "till"]
        rows = [f for f in lint.run(till, every).findings if f["rule"] == "CLIENT-NAN"]
        self.assertEqual([("till", "server.lua", 3)], [(f["resource"], f["file"], f["line"]) for f in rows], rows)
        self.assertIn("depot/server.lua:5", rows[0]["message"])

    def test_functions_of_frameworks(self):
        text = """local QBCore = exports['qb-core']:GetCoreObject()
RegisterNetEvent('fair:pay', function(n)
    local Player = QBCore.Functions.GetPlayer(source)
    n = tonumber(n) or 0
    if n < 1 or n > 500 then return end
    if not Player.Functions.RemoveMoney('cash', n) then return end
    TriggerClientEvent('fair:ride', source)
end)"""
        self.assertEqual([("CLIENT-NAN", "warning", 6)], [(f["rule"], f["level"], f["line"]) for f in self.found(text, "dependency 'qb-core'")])
        self.assertEqual([], self.says(text.replace("qb-core", "qbx_core"), "dependency 'qbx_core'"))  # Qbox asks for a finite number
        self.assertEqual([], self.says("""RegisterNetEvent('fair:pay', function(n)
    local xPlayer = ESX.GetPlayerFromId(source)
    n = tonumber(n) or 0
    if n < 1 or n > 500 then return end
    xPlayer.removeMoney(n)
end)""", "shared_script '@es_extended/imports.lua'"))  # so does ESX

    def test_stock(self):
        text = """local shelf = { bun = { count = 20 } }
RegisterNetEvent('shelf:take', function(item, n)
    local row = shelf[item]
    if not row or n <= 0 or n > row.count then return end
    row.count = row.count - n
end)"""
        self.assertIn("CLIENT-NAN", self.says(text))
        self.assertEqual([], self.says(text.replace("n <= 0", "math.type(n) ~= 'integer' or n <= 0")))


    def test_a_player_object_of_the_server_itself(self):
        """`function self.RemoveMoney()` in one resource, called on what its export returns in others: one finding, at the method."""
        self.resource("kernel", {"server.lua": """local people = {}
local function build(src)
    local self = { money = { cash = 10 } }
    function self.RemoveMoney(kind, amount)
        amount = tonumber(amount)
        if not amount or amount < 0 or self.money[kind] < amount then return false end
        self.money[kind] = self.money[kind] - amount
        return true
    end
    people[src] = self
    return self
end
exports('GetPerson', function(src) return people[src] or build(src) end)
"""})
        call = """RegisterNetEvent('%s', function(n)
    local person = exports.kernel:GetPerson(source)
    n = math.floor(tonumber(n) or 0)
    if n < 1 or n > 50 then return end
    if person.RemoveMoney('cash', n) then TriggerClientEvent('%s:done', source) end
end)
"""
        self.resource("fair", {"server.lua": call % ("fair:ride", "fair:ride") + call % ("fair:swing", "fair:swing")}, "dependency 'kernel'")
        rows = [f for f in lint.run(find_resources(self.dir)).findings if f["rule"] == "CLIENT-NAN"]
        self.assertEqual([("kernel", "error", 4)], [(f["resource"], f["level"], f["line"]) for f in rows], rows)
        self.assertIn("fair:ride", rows[0]["message"])

    def test_an_export_behind_a_function(self):
        self.resource("bag", {"server.lua": """local bags = {}
exports('RemoveItem', function(src, item, count)
    if not bags[src] or count < 1 or bags[src].count < count then return false end
    bags[src].count = bags[src].count - count
    return true
end)
"""})
        self.resource("mill", {"server.lua": """local function inv() return exports.bag end
RegisterNetEvent('mill:grind', function(n)
    n = math.floor(tonumber(n) or 0)
    if n < 1 or n > 50 or not inv():RemoveItem(source, 'grain', n) then return end
    TriggerClientEvent('mill:done', source)
end)
"""}, "dependency 'bag'")
        self.assertEqual([("bag", 2)], [(f["resource"], f["line"]) for f in lint.run(find_resources(self.dir)).findings if f["rule"] == "CLIENT-NAN"])

    def test_what_an_earlier_request_left(self):
        text = WALLET + """local bets = {}
RegisterNetEvent('dice:bet', function(n)
    n = tonumber(n)
    if not n or n <= 0 or n > 100 %s then return end
    bets[source] = { stake = n, at = os.time() }
end)
RegisterNetEvent('dice:lost', function()
    local src, bet = source, bets[source]
    if not bet then return end
    bets[src] = nil
    wallet[src] = wallet[src] - bet.stake
end)"""
        self.one("CLIENT-NAN", text % "", "error", 12, "dice:lost", "kept by event 'dice:bet'")
        self.clean(text % "or n ~= n")

    def test_the_same_cause_is_said_once(self):
        text = """local shelf = { bun = { count = 20 } }
RegisterNetEvent('shelf:take', function(item, n)
    local row = shelf[item]
    if not row or n <= 0 or n > row.count then return end
    row.count = row.count - n
end)
RegisterNetEvent('shelf:put', function(item, n)
    local row = shelf[item]
    if not row or n <= 0 or n > 20 then return end
    row.count = row.count + n
end)"""
        self.assertIn("the same in line 10", self.one("CLIENT-NAN", text, "error", 5)["message"])


class Wrap(Case):
    BUY = WALLET + GIVE + """RegisterNetEvent('bakery:buy', function(data)
    local src, count = source, math.tointeger(data.count)
    if not count or count < 1 %s then return end
    local price = prices[data.item]
    if not price then return end
    local total = price * count
    if wallet[src] < total then return end
    wallet[src] = wallet[src] - total
    give(src, data.item, count)
end)"""

    def test_a_product_without_a_limit(self):
        self.one("CLIENT-WRAP", self.BUY % "", "warning", 8, "`data.count`", "bakery:buy", "wraps")

    def test_a_limit_before_it(self):
        self.clean(self.BUY % "or count > 50", self.BUY % "or count > #prices")

    def test_a_limit_on_the_product_is_none(self):
        """`cash < price * count` is false for a product that wrapped around, however huge the count is."""
        text = WALLET + GIVE + """RegisterNetEvent('bakery:buy', function(item, count)
    local src, price = source, prices[item]
    if not price or math.type(count) ~= 'integer' or count < 1 or wallet[src] < price * count then return end
    %s
    wallet[src] = wallet[src] - price * count
    give(src, item, count)
end)"""
        self.assertEqual(["CLIENT-WRAP"], self.says(text % ""))
        self.clean(text % "if count > 50 then return end", text % "count = math.min(count, 50)")

    def test_a_missing_limit_is_said_once(self):
        """CLIENT-AMOUNT already asks for the same limit."""
        text = WALLET + """RegisterNetEvent('bakery:buy', function(item, count)
    if math.type(count) ~= 'integer' or count < 1 or not prices[item] then return end
    if not exports.ox_inventory:RemoveItem(source, 'money', prices[item] * 3) then return end
    exports.ox_inventory:AddItem(source, item, count * 2)
end)"""
        self.assertEqual([], self.says(text))
        path = self.resource("sample", {"server.lua": text})
        self.assertIn("CLIENT-AMOUNT", {f["rule"] for f in lint.run(find_resources(path)).findings})


class Loops(Case):
    def test_through_fields_helpers_and_lists(self):
        for body in ("for _ = 1, n do placeLoaf() end",
                     "local job = { count = n } for _ = 1, job.count do placeLoaf() end",
                     "bake({ count = n })",
                     "local lines = {} lines[#lines + 1] = { count = n } for _, line in ipairs(lines) do bake(line) end",
                     "local lines = {} table.insert(lines, { count = n }) "
                     "for _, line in ipairs(lines) do for _ = 1, line.count do placeLoaf() end end"):
            text = ("local function bake(line) for _ = 1, line.count do placeLoaf() end end\n"
                    "RegisterNetEvent('bakery:bake', function(n)\n    n = tonumber(n) or 0\n    %s\n    " + body + "\nend)")
            with self.subTest(body):
                self.assertEqual(["CLIENT-LOOP"], [x for x in self.says(text % "if n < 1 then return end") if x == "CLIENT-LOOP"])
                self.assertEqual([], self.says(text % "if n < 1 or n > 20 then return end"))

    def test_loops_that_end(self):
        self.clean("RegisterNetEvent('bakery:bake', function(list) for i = 1, #list do placeLoaf(i) end end)",
                   "RegisterNetEvent('bakery:bake', function(n) for i = 1, n do if not oven[i] then break end placeLoaf(i) end end)")

    def test_the_position_in_a_list_is_no_value_of_the_client(self):
        self.clean("""local trays = {}
RegisterNetEvent('bakery:trays', function(list)
    if type(list) ~= 'table' or #list > 5 then return end
    trays[source] = {}
    for i, name in ipairs(list) do trays[source][i] = tostring(name):sub(1, 20) end
end)""")


class Price(Case):
    def test_zero_counts_as_paid(self):
        text = """local function pay(src, price)
    if price <= 0 then return true end
    return Bank.TakeMoney(src, price)
end
RegisterNetEvent('paint:buy', function(job)
    if pay(source, %s) then paintCar(source) end
end)"""
        self.one("CLIENT-PRICE", text % "job.price or Config.Price", "error", 6, "`job.price`", "paint:buy", "0")
        self.clean(text % "Config.Prices[job.kind] or Config.Price", text % "Config.Price")

    def test_the_client_says_what_goods_cost(self):
        text = """local Prices = { bun = 4 }
RegisterNetEvent('stall:buy', function(item, price, n)
    local Player = QBCore.Functions.GetPlayer(source)
    if math.type(price) ~= 'integer' or price < 1 or price > 5000 or not Prices[item] then return end
    %s
    if Player.Functions.RemoveMoney('cash', price) then Player.Functions.AddItem(item, 1) end
end)"""
        self.one("CLIENT-PRICE", text % "", "error", 6, "`price`", "stall:buy", "Player.Functions.AddItem")
        self.clean(text % "price = Prices[item]", text % "if price ~= Prices[item] then return end")

    def test_the_client_says_what_one_piece_costs(self):
        text = """RegisterNetEvent('kiosk:buy', function(item, n, price)
    local Player = QBCore.Functions.GetPlayer(source)
    if math.type(n) ~= 'integer' or n < 1 or n > 10 or math.type(price) ~= 'integer' or price < 1 or not Goods[item] then return end
    if Player.Functions.RemoveMoney('cash', %s * n) then Player.Functions.AddItem(item, n) end
end)"""
        self.one("CLIENT-PRICE", text % "price", "error", 4, "`price`", "kiosk:buy", "the server's own table")
        self.clean(text % "Goods[item].price")

    def test_money_for_money(self):
        self.clean("""RegisterNetEvent('bank:put', function(n)
    local Player = QBCore.Functions.GetPlayer(source)
    if math.type(n) ~= 'integer' or n < 1 or n > 5000 then return end
    if Player.Functions.RemoveMoney('cash', n) then Player.Functions.AddMoney('bank', n) end
end)""", """RegisterNetEvent('casino:chips', function(n)
    local Player = QBCore.Functions.GetPlayer(source)
    if math.type(n) ~= 'integer' or n < 1 or n > 5000 then return end
    if Player.Functions.RemoveMoney('cash', n) then Player.Functions.AddItem('chip', n) end
end)""")


class Rows(Case):
    def test_nobody_asks_whose_row_it_is(self):
        self.one("CLIENT-ROW", "RegisterNetEvent('notes:remove', function(id)\n    MySQL.query.await('DELETE FROM notes WHERE id = ?', { id })\nend)",
                 "warning", 2, "`id`", "notes:remove", "owner")
        self.one("CLIENT-ROW", """RegisterNetEvent('notes:edit', function(id, text)
    local rows = MySQL.update.await('UPDATE notes SET body = ? WHERE id = ?', { text, id })
    if not rows then return end
end)""", "warning", 2)
        self.one("CLIENT-ROW", """RegisterNetEvent('notes:edit', function(id, text)
    local row = MySQL.single.await('SELECT * FROM notes WHERE id = ?', { id })
    if not row then return end
    MySQL.update.await('UPDATE notes SET body = ? WHERE id = ?', { text, id })
end)""", "warning", 4)

    def test_giving_it_to_the_sender_is_no_owner_check(self):
        self.one("CLIENT-ROW", """RegisterNetEvent('notes:claim', function(id)
    local who = GetPlayerIdentifierByType(source, 'license')
    MySQL.update.await('UPDATE notes SET owner = ? WHERE id = ?', { who, id })
end)""", "warning", 3)

    def test_through_a_small_database_module(self):
        text = """local Notes = {}
function Notes.Remove(id, who) return MySQL.query.await('DELETE FROM notes WHERE id = ? %s', { id, who }) end
RegisterNetEvent('notes:remove', function(id) Notes.Remove(id, GetPlayerIdentifierByType(source, 'license')) end)"""
        self.one("CLIENT-ROW", text % "", "warning", 2, "notes:remove")
        self.clean(text % "AND owner = ?")

    def test_rows_of_the_sender(self):
        self.clean("""RegisterNetEvent('notes:remove', function(id)
    local who = GetPlayerIdentifierByType(source, 'license')
    MySQL.query.await('DELETE FROM notes WHERE id = ? AND owner = ?', { id, who })
end)""", """RegisterNetEvent('notes:remove', function(id)
    local who = GetPlayerIdentifierByType(source, 'license')
    local row = MySQL.single.await('SELECT owner FROM notes WHERE id = ?', { id })
    if not row or row.owner ~= who then return end
    MySQL.query.await('DELETE FROM notes WHERE id = ?', { id })
end)""", """RegisterNetEvent('notes:remove', function(id)
    if not IsPlayerAceAllowed(source, 'notes.admin') then return end
    MySQL.query.await('DELETE FROM notes WHERE id = ?', { id })
end)""", "RegisterNetEvent('notes:add', function(text) MySQL.insert('INSERT INTO notes (body) VALUES (?)', { text }) end)")

    def test_a_name_the_sender_took_on_earlier(self):
        """One request signs in under a name, the next deletes what belongs to that name."""
        text = """local signed = {}
RegisterNetEvent('notes:as', function(pen)
    local src = source
    if type(pen) ~= 'string' or #pen > 20 then return end
    %s
    signed[src] = pen
end)
RegisterNetEvent('notes:remove', function(id)
    local pen = signed[source]
    if not pen then return end
    MySQL.update.await('DELETE FROM notes WHERE id = ? AND pen = ?', { id, pen })
end)
AddEventHandler('playerDropped', function() signed[source] = nil end)"""
        self.clean(text % """local me = GetPlayerIdentifierByType(src, 'license')
    if not MySQL.scalar.await('SELECT 1 FROM pens WHERE pen = ? AND owner = ?', { pen, me }) then return end""")
        self.one("CLIENT-ROW", text % "", "warning", 11)

    def test_compared_with_the_sender_in_another_way(self):
        """The row was looked up with the id, and one of its columns is held against something of the server."""
        text = """RegisterNetEvent('stable:rename', function(id, name)
    local me = Riders[source]
    local horse = MySQL.single.await('SELECT stable FROM horses WHERE id = ?', { id })
    %s
    MySQL.update.await('UPDATE horses SET name = ? WHERE id = ?', { name, id })
end)"""
        self.one("CLIENT-ROW", text % "if not horse then return end", "warning", 5, "`id`")
        self.clean(text % "if not horse or horse.stable ~= me.stable then return end")

    def test_a_comparison_after_the_statement(self):
        """The cache is searched for the row that was changed already, whoever owns it."""
        text = """local mine = {}
RegisterNetEvent('stable:rename', function(id, name)
    local src = source
    %s
    MySQL.update.await('UPDATE horses SET name = ? WHERE id = ?', { name, id })
    %s
end)"""
        search = "for _, horse in ipairs(mine[src]) do if horse.id == id then %s end end"
        self.one("CLIENT-ROW", text % ("", search % "horse.name = name"), "warning", 5, "`id`")
        self.clean(text % ("local found " + search % "found = horse" + " if not found then return end", ""))

    def test_counting_is_open_to_all(self):
        self.clean("RegisterNetEvent('song:like', function(id) MySQL.update('UPDATE songs SET likes = likes + 1 WHERE id = ?', { id }) end)")

    def test_a_table_of_rights(self):
        text = """local rights = { boss = { edit = true } }
local function can(src, what) local r = rights[Player(src).state.rank] return r and r[what] end
RegisterNetEvent('notes:remove', function(id)
    %s
    MySQL.query.await('DELETE FROM notes WHERE id = ?', { id })
end)"""
        self.clean(text % "if not can(source, 'edit') then return end")


class Fractions(Case):
    BAG = """local bag = {}
RegisterNetEvent('bag:move', function(from, to)
    local mine = bag[source]
    %s
    if not to or to < 1 or to > 40 or not mine[from] then return end
    mine[to], mine[from] = mine[from], nil
end)"""

    def test_a_slot_between_two_slots(self):
        self.one("CLIENT-FRACTION", self.BAG % "to = tonumber(to)", "warning", 6, "`to`", "7.5", "if to and to % 1 ~= 0")
        self.clean(self.BAG % "to = math.tointeger(to)", self.BAG % "if math.type(to) ~= 'integer' then return end",
                   self.BAG % "to = tonumber(to) if not to or to % 1 ~= 0 then return end")

    def test_a_rank_that_is_stored(self):
        text = """local crews = {}
RegisterNetEvent('crew:rank', function(who, rank)
    local crew = crews[source]
    if not crew or crew.boss ~= source or not crew.members[who] then return end
    rank = tonumber(rank)
    if not rank or rank < 0 or rank > 4 then return end
    %s
    crew.members[who].rank = rank
end)"""
        self.one("CLIENT-FRACTION", text % "", "warning", 8, "`rank`")
        self.clean(text % "rank = math.floor(rank)", text % "if not Ranks[rank] then return end")

    def test_the_highest_entry_as_a_fallback(self):
        text = """local ranks = { 'guest', 'member', 'boss' }
local function rightsOf(level) return ranks[level + 1] or ranks[%s] end
RegisterNetEvent('club:rights', function(level)
    if %s then return end
    open(source, rightsOf(level))
end)"""
        self.one("CLIENT-FRACTION", text % ("#ranks", "level < 0 or level > 2"), "warning", 2, "highest", "ranks[1]")
        self.clean(text % ("1", "level < 0 or level > 2"), text % ("#ranks", "math.type(level) ~= 'integer' or level < 0 or level > 2"))


    def test_the_tablet_in_the_pocket_is_no_rank(self):
        """`allowed(src)` may ask for an item only, so what follows is checked like for everybody."""
        text = WALLET + """local function allowed(src) return exports.ox_inventory:GetItemCount(src, 'tablet') > 0 end
RegisterNetEvent('market:pay', function(n)
    if not allowed(source) then return end
    n = tonumber(n) or 0
    if n <= 0 or wallet[source] < n then return end
    wallet[source] = wallet[source] - n
end)"""
        self.assertEqual(["CLIENT-NAN"], self.says(text))
        self.clean(text.replace("not allowed(source)", "not IsPlayerAceAllowed(source, 'market')"))


class Carts(Case):
    CART = GIVE + """local shelf = { { name = 'bun', stock = 5 }, { name = 'cake', stock = 1 } }
RegisterNetEvent('stall:order', function(cart)
    %s
    for _, line in ipairs(cart) do
        local item = shelf[line.slot]
        if not item or math.type(line.count) ~= 'integer' or line.count < 1 then return end
        %s
    end
    for _, line in ipairs(cart) do
        local item = shelf[line.slot]
        give(source, item.name, line.count)
        item.stock = item.stock - line.count
    end
end)"""

    def test_the_same_line_twice(self):
        self.one("CLIENT-CART", self.CART % ("", "if line.count > item.stock then return end"), "warning", 8, "`cart`", "stall:order", "twice")

    def test_a_list_put_together_from_it(self):
        text = """local shelf = { { name = 'bun', stock = 5 } }
RegisterNetEvent('stall:order', function(cart)
    local lines = {}
    for _, line in ipairs(cart) do
        local item, n = shelf[line.slot], math.tointeger(line.count)
        if not item or not n or n < 1 or n > item.stock then return end
        lines[#lines + 1] = { item = item, count = n }
    end
    for _, x in ipairs(lines) do x.item.stock = x.item.stock - x.count end
end)"""
        self.one("CLIENT-CART", text, "warning", 6)

    def test_repeats_are_refused_or_added_up(self):
        stock = "if line.count > item.stock then return end"
        self.clean(self.CART % ("local seen = {}", stock + " if seen[line.slot] then return end seen[line.slot] = true"),
                   self.CART % ("local want = {}", "want[line.slot] = (want[line.slot] or 0) + line.count "
                                "if want[line.slot] > item.stock then return end"))

    def test_checked_and_taken_line_by_line(self):
        self.clean(GIVE + """local shelf = { { name = 'bun', stock = 5 } }
RegisterNetEvent('stall:order', function(cart)
    for _, line in ipairs(cart) do
        local item = shelf[line.slot]
        if not item or math.type(line.count) ~= 'integer' or line.count < 1 or line.count > item.stock then return end
        item.stock = item.stock - line.count
        give(source, item.name, line.count)
    end
end)""")


class Keys(Case):
    def test_a_cooldown_under_the_place_of_the_client(self):
        text = """local dug, Beaches = {}, { north = vec3(1, 2, 3) }
RegisterNetEvent('beach:dig', function(pos)
    if not Beaches.north or #(GetEntityCoords(GetPlayerPed(source)) - Beaches.north) > 90.0 then return end
    local key = ('%d:%d'):format(pos.x // 1, pos.y // 1)
    if dug[key] then return end
    dug[key] = true
    exports.ox_inventory:AddItem(source, 'shell', 1)
end)"""
        self.one("CLIENT-KEY", text, "warning", 6, "`dug`", "beach:dig", "`pos.x`")

    def test_keys_the_server_knows(self):
        self.clean("""local dug, Beaches = {}, { north = vec3(1, 2, 3) }
RegisterNetEvent('beach:dig', function(name)
    local spot = Beaches[name]
    if not spot or #(GetEntityCoords(GetPlayerPed(source)) - spot) > 9.0 or dug[name] then return end
    dug[name] = true
    exports.ox_inventory:AddItem(source, 'shell', 1)
end)""", """local last, spot = {}, vec3(1, 2, 3)
RegisterNetEvent('beach:dig', function(pos)
    local src, now = source, os.time()
    if #(GetEntityCoords(GetPlayerPed(src)) - spot) > 90.0 or (last[src] or 0) + 60 > now then return end
    last[src] = now
    exports.ox_inventory:AddItem(src, 'shell', 1)
end)""")

    def test_one_thing_under_many_keys(self):
        text = """local vaults, cooldown = { { loot = 'coin' } }, {}
RegisterNetEvent('vault:open', function(box)
    %s
    local v = vaults[tonumber(box)]
    if not v or (cooldown['box' .. box] or 0) > os.time() then return end
    cooldown['box' .. box] = os.time() + 600
    exports.ox_inventory:AddItem(source, v.loot, 1)
end)"""
        self.one("CLIENT-KEY", text % "", "warning", 6, "`box`", "'01'", "tonumber")
        self.clean(text % "box = math.tointeger(tonumber(box)) if not box then return end")


    def test_what_another_request_remembered(self):
        text = """local open, robbed, Houses = {}, {}, { { at = vec3(1, 2, 3) } }
RegisterNetEvent('house:enter', function(id)
    if not Houses[tonumber(id)] or #(GetEntityCoords(GetPlayerPed(source)) - Houses[tonumber(id)].at) > 3.0 then return end
    open[source] = { house = %s }
end)
RegisterNetEvent('house:loot', function()
    local src, visit = source, open[source]
    if not visit or robbed[visit.house] then return end
    robbed[visit.house] = os.time()
    exports.ox_inventory:AddItem(src, 'radio', 1)
end)"""
        self.assertIn("CLIENT-KEY", self.says(text % "id"))
        self.clean(text % "tonumber(id)")

    def test_two_tables_of_the_same_name(self):
        """Two files, two tables: two findings."""
        text = """local dug = {}
RegisterNetEvent('%s:dig', function(pos)
    local key = ('%%d:%%d'):format(pos.x // 1, pos.y // 1)
    if dug[key] then return end
    dug[key] = true
    exports.ox_inventory:AddItem(source, 'shell', 1)
end)"""
        path = self.resource("sample", {"server_a.lua": text % "beach", "server_b.lua": text % "lake"})
        self.assertEqual(["server_a.lua", "server_b.lua"], [f["file"] for f in lint.run(find_resources(path)).findings if f["rule"] == "CLIENT-KEY"])


class Spots(Case):
    def test_near_a_place_the_client_names(self):
        text = """local Loot, last = { shell = 'shell', chest = 'gold' }, {}
RegisterNetEvent('dig:start', function(pos, kind)
    local src, now = source, os.time()
    if #(GetEntityCoords(GetPlayerPed(src)) - pos) > 5.0 or (last[src] or 0) + 5 > now then return end
    last[src] = now
    if not Loot[kind] then return end
    exports.ox_inventory:AddItem(src, Loot[kind], 1)
end)"""
        self.one("CLIENT-SPOT", text, "warning", 7, "`pos`", "`kind`", "dig:start")

    def test_a_trip_with_both_ends_from_the_client(self):
        text = """local trips, wallet = {}, {}
RegisterNetEvent('ride:start', function(from) trips[source] = { from = from, at = os.time() } end)
RegisterNetEvent('ride:done', function(from, to)
    local src, trip = source, trips[source]
    if not trip or os.time() - trip.at < 60 then return end
    trips[src] = nil
    local metres = #(to - from)
    if not (metres <= 3000) then return end
    wallet[src] = wallet[src] + math.floor(metres)
end)"""
        self.one("CLIENT-SPOT", text, "warning", 9, "`from`", "`to`")

    def test_a_distance_is_said_once(self):
        """Without any limit the place is still what is wrong, and a distance is never negative."""
        path = self.resource("sample", {"server.lua": """local start = {}
RegisterNetEvent('ride:done', function(dest)
    local src = source
    local metres = #(dest - start[src])
    start[src] = nil
    exports.ox_inventory:AddItem(src, 'money', metres * 2)
end)
AddEventHandler('playerDropped', function() start[source] = nil end)"""})
        self.assertEqual({"CLIENT-SPOT"}, {f["rule"] for f in lint.run(find_resources(path)).findings if f["rule"].startswith("CLIENT-")})

    def test_a_place_kept_since_the_start(self):
        text = """local jobs, Yards = {}, { north = vec3(1, 2, 3) }
RegisterNetEvent('tow:start', function(spot) jobs[source] = { spot = %s } end)
RegisterNetEvent('tow:done', function()
    local src, job = source, jobs[source]
    if not job or #(GetEntityCoords(GetPlayerPed(src)) - job.spot) > 10.0 then return end
    jobs[src] = nil
    exports.ox_inventory:AddItem(src, 'money', 200)
end)"""
        self.one("CLIENT-SPOT", text % "spot", "warning", 7, "`jobs[source].spot`", "kept by event 'tow:start'")
        self.clean(text % "Yards[spot]")

    def test_places_of_the_server(self):
        self.clean("""local Spots, last = { { at = vec3(1, 2, 3), item = 'shell' } }, {}
RegisterNetEvent('dig:start', function(i)
    local src, now, spot = source, os.time(), Spots[i]
    if not spot or #(GetEntityCoords(GetPlayerPed(src)) - spot.at) > 5.0 or (last[src] or 0) + 5 > now then return end
    last[src] = now
    exports.ox_inventory:AddItem(src, spot.item, 1)
end)""")


class Saved(Case):
    def test_a_whole_table_goes_into_the_database(self):
        text = """local function save(id, data) MySQL.update('UPDATE horses SET state = ? WHERE id = ? AND owner = ?', data) end
RegisterNetEvent('stable:park', function(id, state)
    local who = GetPlayerIdentifierByType(source, 'license')
    %s
end)"""
        self.one("CLIENT-SAVED", text % "MySQL.update('UPDATE horses SET state = ? WHERE id = ? AND owner = ?', { json.encode(state), id, who })",
                 "warning", 4, "`state`", "stable:park", "horses")
        self.one("CLIENT-SAVED", text % "save(id, { json.encode(state), id, who })", "warning", 1, "`state`", "stable:park")

    def test_a_copy_with_fixed_keys(self):
        self.clean("""RegisterNetEvent('stable:park', function(id, state)
    local who = GetPlayerIdentifierByType(source, 'license')
    local copy = { mood = tonumber(state.mood), fed = state.fed == true }
    MySQL.update('UPDATE horses SET state = ? WHERE id = ? AND owner = ?', { json.encode(copy), id, who })
end)""", """local KEYS = { 'mood', 'fed' }
RegisterNetEvent('stable:park', function(id, state)
    local who, copy = GetPlayerIdentifierByType(source, 'license'), {}
    for _, k in ipairs(KEYS) do copy[k] = state[k] end
    MySQL.update('UPDATE horses SET state = ? WHERE id = ? AND owner = ?', { json.encode(copy), id, who })
end)""", """RegisterNetEvent('stable:park', function(id, state)
    local who = GetPlayerIdentifierByType(source, 'license')
    if not exports.stable:Valid(state) then return end
    MySQL.update('UPDATE horses SET state = ? WHERE id = ? AND owner = ?', { json.encode(state), id, who })
end)""")

    def test_what_every_player_gets_to_see(self):
        text = """local decor, homes = {}, {}
RegisterNetEvent('decor:save', function(home, list)
    if not homes[home] or homes[home].owner ~= source then return end
    %s
    decor[home] = list
    TriggerClientEvent('decor:show', -1, home, list)
end)"""
        self.one("CLIENT-SAVED", text % "", "info", 5, "`list`", "every player")
        self.clean(text % "for _, x in ipairs(list) do if #(x.pos - homes[home].at) > 60.0 then return end end")


class Plates(Case):
    def test_storage_by_plate_or_state(self):
        text = """RegisterNetEvent('boot:open', function(net)
    local veh = NetworkGetEntityFromNetworkId(net)
    if not DoesEntityExist(veh) or #(GetEntityCoords(GetPlayerPed(source)) - GetEntityCoords(veh)) > 5.0 then return end
    local plate = %s
    exports.ox_inventory:forceOpenInventory(source, 'stash', 'boot_' .. plate)
end)"""
        self.one("CLIENT-PLATE", text % "Entity(veh).state.oldPlate or GetVehicleNumberPlateText(veh)", "warning", 5,
                 "oldPlate", "sv_stateBagStrictMode")
        self.clean(text % "plates[veh] if not plate then return end")

    def test_a_server_that_forbids_it(self):
        """With strict mode on, clients cannot write the state."""
        root = self.dir / "server"
        text = """RegisterNetEvent('boot:open', function(net)
    local veh = NetworkGetEntityFromNetworkId(net)
    exports.ox_inventory:forceOpenInventory(source, 'stash', 'boot_' .. Entity(veh).state.oldPlate)
end)"""
        shut = self.resource("server/resources/boot", {"server.lua": text})
        (root / "server.cfg").write_text("setr sv_stateBagStrictMode true\nensure boot\n", encoding="utf-8")
        self.assertEqual([], [f for f in lint.run(find_resources(shut), root=root).findings if f["rule"] == "CLIENT-PLATE"])


class Waits(Case):
    SHELF = """local shelves, loading = {}, {}
local function shelf(id)
    if shelves[id] then return shelves[id] end
    %s
    local row = MySQL.single.await('SELECT * FROM shelves WHERE id = ?', { id })
    %s
    shelves[id] = json.decode(row.data)
    return shelves[id]
end
lib.callback.register('shelf:look', function(src, id) return shelf(id) end)"""

    WRITES = "\nlib.callback.register('shelf:put', function(src, id, i) local s = shelf(id) s[i] = src end)"

    def test_two_build_the_same(self):
        self.one("WAIT-TWICE", self.SHELF % ("", "") + self.WRITES, "info", 7, "`shelves[id]`", "line 5")

    def test_a_cache_nobody_writes_into(self):
        """Read twice, the same both times: no harm."""
        self.clean(self.SHELF % ("", ""))

    def test_one_at_a_time_through_a_lock(self):
        self.clean("""local out = {}
exports('Spawn', function(id)
    return Locked('car:' .. id, function()
        if out[id] then return false end
        local row = MySQL.single.await('SELECT * FROM cars WHERE id = ?', { id })
        out[id] = row
        out[id].since = os.time()
        return row
    end)
end)""", """local known = {}
local function load(key) return MySQL.single.await('SELECT * FROM users WHERE license = ?', { key }) end
exports('Id', function(key)
    if not known[key] then known[key] = Locked(key, load, key) end
    known[key].seen = true
    return known[key]
end)""")

    def test_looked_at_again_or_marked_before(self):
        self.clean(self.SHELF % ("", "if shelves[id] then return shelves[id] end") + self.WRITES,
                   self.SHELF % ("if loading[id] then return Citizen.Await(loading[id]) end loading[id] = promise.new()", "") + self.WRITES)

    def test_paid_before_it_is_marked(self):
        text = """local function refund(id)
    local row = MySQL.single.await('SELECT * FROM orders WHERE id = ?', { id })
    if not row or row.status ~= 'paid' then return end
    %s
end
lib.callback.register('shop:refund', function(src, id) if IsPlayerAceAllowed(src, 'shop') then refund(id) end end)"""
        self.one("WAIT-TWICE", text % "Bank.AddMoney(row.owner, row.sum) "
                 "MySQL.update.await(\"UPDATE orders SET status = 'refunded' WHERE id = ?\", { id })",
                 "warning", 4, "line 2", "orders", "AND status = 'paid'")
        self.clean(text % ("local n = MySQL.update.await(\"UPDATE orders SET status = 'refunded' WHERE id = ? AND status = 'paid'\", { id }) "
                           "if n == 1 then Bank.AddMoney(row.owner, row.sum) end"))

    def test_a_row_read_by_the_caller_or_a_helper(self):
        text = """local function order(id) return MySQL.single.await('SELECT * FROM orders WHERE id = ?', { id }) end
local function refund(row)
    if row.status ~= 'paid' then return end
    Bank.AddMoney(row.owner, row.sum)
    MySQL.update.await("UPDATE orders SET status = 'refunded' WHERE id = ?", { row.id })
end
lib.callback.register('shop:refund', function(src, id) if IsPlayerAceAllowed(src, 'shop') then refund(order(id)) end end)"""
        self.one("WAIT-TWICE", text, "warning", 4, "`status`", "orders")
        self.clean(text.replace("local function refund(row)\n",
                                "local function refund(row)\n    if not Bank.RemoveMoney('shop', row.sum) then return end\n"))

    def test_named_before_it_is_asked_for(self):
        self.one("WAIT-TWICE", """local rows = {}
local function row(id)
    local known = rows[id]
    if known then return known end
    rows[id] = MySQL.single.await('SELECT * FROM shelves WHERE id = ?', { id })
    return rows[id]
end
lib.callback.register('shelf:look', function(src, id) row(id).seen = src return row(id) end)""", "info", 5, "line 3")

    def test_a_busy_mark_after_the_wait(self):
        text = """local busy = {}
RegisterNetEvent('rent:car', function()
    local src = source
    if busy[src] then return end
    %s
    local car = lib.callback.await('rent:where', src)
    %s
end)"""
        self.one("WAIT-TWICE", text % ("", "busy[src] = car"), "warning", 7, "`busy[src]`", "line 6")
        self.clean(text % ("busy[src] = true", "busy[src] = nil"), text % ("busy[src] = true", "busy[src] = car"))


class Stashes(Case):
    def test_a_locker_for_one(self):
        text = """RegisterNetEvent('desk:locker', function()
    local who = GetPlayerIdentifierByType(source, 'license')
    exports.ox_inventory:RegisterStash('locker_' .. who, 'Locker', 40, 100000%s)
end)"""
        self.one("STASH-OWNER", text % "", "warning", 3, "locker_", "owner")
        self.clean(text % ", who", text.replace("'locker_' .. who", "'locker_room'") % "", text % ", false, { police = 0 }")

    def test_a_stash_function_of_a_framework(self):
        text = """RegisterNetEvent('desk:locker', function()
    local who = GetPlayerIdentifierByType(source, 'license')
    exports.bags:RegisterStash('locker_' .. who, { slots = 40, coords = desk, range = 3.0%s })
end)"""
        self.one("STASH-OWNER", text % "", "warning", 3)
        self.clean(text % ", owner = who", text % ", canOpen = function(src) return isTheirs(src, who) end")


class Surface(Case):
    def rows(self, path) -> dict:
        found = find_resources(path)
        code = Code(found)
        return {r["name"]: r for res in found for r in ways(code, res)}

    def test_each_way_shows_what_belongs_to_it(self):
        rows = self.rows(KIT)
        for way in ("bakery:buy", "florist:tip"):
            hit = [p for p in rows[way]["problems"] if p["rule"] == "CLIENT-NAN"]
            self.assertEqual(["purse/server/purse.lua"], [p["file"] for p in hit], rows[way]["problems"])
        self.assertNotIn("CLIENT-NAN", {p["rule"] for p in rows["florist:rent"]["problems"]})

    def test_a_way_whose_finding_stands_elsewhere(self):
        """Two places with one cause are one finding; each way still shows it."""
        path = self.resource("shelf", {"server.lua": """local shelf = { bun = { count = 20 } }
RegisterNetEvent('shelf:take', function(item, n)
    if not shelf[item] or n <= 0 or n > 20 then return end
    shelf[item].count = shelf[item].count - n
end)
RegisterNetEvent('shelf:put', function(item, n)
    if not shelf[item] or n <= 0 or n > 20 then return end
    shelf[item].count = shelf[item].count + n
end)
"""})
        rows = self.rows(path)
        for way in ("shelf:take", "shelf:put"):
            self.assertEqual([("CLIENT-NAN", 4)], [(p["rule"], p["line"]) for p in rows[way]["problems"]], way)

    @needs("sim")
    def test_the_spec_shows_the_hole_and_accepts_the_repair(self):
        shutil.copytree(KIT, self.dir / "kit")
        shop, purse = self.dir / "kit" / "florist", self.dir / "kit" / "purse" / "server" / "purse.lua"
        run("surface", shop, "--spec", code=0)
        spec = (shop / "tests" / "surface_spec.lua").read_text(encoding="utf-8")
        for word in ("0 / 0", "1 / 0", "0.5", "1 << 62", "sim:export('purse', 'Money', stranger.id)", "the same entry twice"):
            self.assertIn(word, spec)
        bad = run("test", shop, code=1)
        self.assertEqual(["event florist:tip: garbage"], [f["name"] for f in bad["failures"]])
        self.assertIn("NaN as argument 1: the balance is still a number", bad["failures"][0]["message"])
        text = purse.read_text(encoding="utf-8")
        purse.write_text(text.replace("not amount or amount < 0", "not amount or amount ~= amount or amount < 0"), encoding="utf-8", newline="\n")
        self.assertEqual(0, run("test", shop, code=0)["failed"])

    @needs("sim", "libs", "qbcore")
    def test_the_spec_with_a_framework(self):
        """The place, the goods and a list are read from the code, so that the call gets as far as the money."""
        text = """local QBCore = exports['qb-core']:GetCoreObject()
local DESK <const> = vector3(25.7, -1347.3, 29.5)
local MENU = { { item = 'sandwich', price = 4 }, { item = 'water_bottle', price = 2 } }

RegisterNetEvent('deli:order', function(lines)
    local src, total = source, 0
    local Player = QBCore.Functions.GetPlayer(src)
    if not Player or type(lines) ~= 'table' or #lines > 5 then return end
    if #(GetEntityCoords(GetPlayerPed(src)) - DESK) > 3.0 then return end
    for _, line in ipairs(lines) do
        local dish, count = type(line) == 'table' and MENU[line.dish], type(line) == 'table' and line.count
        if not dish or math.type(count) ~= 'integer' or count < 1%s then return end
        total = total + dish.price * count
    end
    if total < 0 or not Player.Functions.RemoveMoney('cash', total, 'deli') then return end
    for _, line in ipairs(lines) do exports['qb-inventory']:AddItem(src, MENU[line.dish].item, line.count, false, false, 'deli') end
end)
"""
        path = self.resource("deli", {"server.lua": text % ""}, "dependency 'qb-core'")
        run("surface", path, "--spec", code=0)
        spec = (path / "tests" / "surface_spec.lua").read_text(encoding="utf-8")
        for word in ("local HERE <const> = vector3(25.7, -1347.3, 29.5)", "{ 'sandwich', 'water_bottle' }", "dish = 1", "count = 1"):
            self.assertIn(word, spec)
        self.write("deli/server.lua", text % " or count > 20")
        self.assertEqual(0, run("test", path, "--framework", "qbcore", code=0)["failed"])

    def test_values_worth_trying(self):
        rows = self.rows(KIT)
        said = " ".join(rows["bakery:order"]["try"])
        for word in ("0/0", "2^53", "the same entry twice"):
            self.assertIn(word, said)


if __name__ == "__main__":
    unittest.main()

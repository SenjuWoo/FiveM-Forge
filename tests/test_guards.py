"""Permission checks a project wrote itself, writes to who-may-do-what, and correct limits that were reported as missing."""
import json
import unittest

from support import Temp, run

from fivemforge import lint
from fivemforge.resources import find_resources

RIGHTS = """
local ranks <const> = { user = 0, staff = 1, boss = 2 }
local handlers, roles = {}, {}

local function roleOf(src)
    local p = QBCore.Functions.GetPlayer(src)
    return p and roles[p.PlayerData.citizenid] or 'user'
end

local function has(src, need)
    if src == 0 or IsPlayerAceAllowed(src, 'kit.' .. need) then return true end
    return ranks[roleOf(src)] >= ranks[need]
end

exports('Has', has)
exports('Register', function(name, fn, need)
    handlers[name] = { fn = fn, need = need }
end)

RegisterNetEvent('kit:ask', function(name, id, ...)
    local src = source
    local h = handlers[name]
    if not h then return end
    if h.need and not has(src, h.need) then return end
    TriggerClientEvent('kit:answer', src, id, h.fn(src, ...))
end)
"""
SET = """
RegisterNetEvent('kit:setRole', function(target, role)
    %s
    local p = QBCore.Functions.GetPlayer(tonumber(target))
    if not p or not ranks[role] then return end
    roles[p.PlayerData.citizenid] = role
    MySQL.insert('INSERT INTO kit_roles (citizenid, role) VALUES (?, ?)', { p.PlayerData.citizenid, role })
end)
"""


class Code(Temp):
    def rows(self, *rules: str) -> list[dict]:
        found = find_resources(self.dir)
        return [f for f in lint.run(found, found, root=self.dir).findings if not rules or f["rule"].startswith(rules)]

    def ways(self, path) -> dict:
        return {w["way"].split("(")[0].split(" ", 1)[1]: w for w in run("surface", path, "--full")["detail"]}


class Rights(Code):
    def test_a_client_that_names_its_own_role(self):
        self.resource("kit", {"server.lua": RIGHTS + SET % ""}, "dependency 'qb-core'")
        rows = self.rows("CLIENT-RIGHT")
        self.assertEqual([("error", "server.lua")], [(r["level"], r["file"]) for r in rows], rows)
        self.assertIn("`role`", rows[0]["message"])
        self.assertIn("kit:setRole", rows[0]["message"])
        self.assertEqual(1, len(self.ways(self.dir / "kit")["kit:setRole"]["problems"]))

    def test_being_loaded_is_no_right(self):
        """The home-made core: `if not Players[source] then return end` and then the role as sent, into a field, by variable or by index."""
        head = """
            local Players = {}
            RegisterNetEvent('hf:load', function() Players[source] = { id = GetPlayerIdentifierByType(source, 'license'), role = 'user' } end)
            RegisterNetEvent('hf:set', function(target, role)
                local me = Players[source]
                if not me then return end
                %s
            end)"""
        them = "local them = Players[target]\n if not them then return end\n them.role = role\n"
        for name, code, found in (
            ("field and row", them + "MySQL.update('UPDATE hf_players SET role = ? WHERE id = ?', { role, them.id })", True),
            ("own row", "MySQL.update('UPDATE hf_players SET role = ? WHERE id = ?', { role, me.id })", True),
            ("by index", "Players[target].admin = role", True),
            ("his role is asked", "if me.role ~= 'admin' then return end\n" + them, False),
            ("asked around it", "if me.role == 'admin' then Players[target].role = role end", False),
        ):
            with self.subTest(name):
                self.resource("hf", {"server.lua": head % code})
                self.assertEqual([("error", "server.lua")] * found, [(r["level"], r["file"]) for r in self.rows("CLIENT-RIGHT")])

    def test_the_check_of_the_project_is_named(self):
        self.resource("kit", {"server.lua": RIGHTS + SET % "if not has(source, 'boss') then return end"}, "dependency 'qb-core'")
        self.assertEqual([], self.rows("CLIENT-RIGHT"))
        self.assertEqual("those who pass has(source, 'boss')", self.ways(self.dir / "kit")["kit:setRole"]["who"])

    def test_who_gets_through_a_comparison(self):
        """`if role ~= 'admin' then return end` was shown as "those who pass role ~= 'admin'"; a check around the write as "everyone"."""
        for code, who in (
            ("if me.role ~= 'admin' then return end Players[target].role = role", "those who pass me.role == 'admin'"),
            ("if me.role == 'user' then return end Players[target].role = role", "those who pass me.role ~= 'user'"),
            ("if me.role == 'admin' then Players[target].role = role end", "those who pass me.role == 'admin'"),
            ("if me.grade < 3 then return end Players[target].role = role", "those who pass me.grade >= 3"),
            ("Players[target].role = role if me.role ~= 'admin' then return end", "everyone"),
        ):
            with self.subTest(code):
                res = self.resource("hf", {"server.lua": """
                    local Players = {}
                    RegisterNetEvent('hf:load', function() Players[source] = { role = 'user', grade = 0 } end)
                    RegisterNetEvent('hf:set', function(target, role)
                        local me = Players[source]
                        if not me or not Players[target] then return end
                        %s
                    end)""" % code})
                self.assertEqual(who, self.ways(res)["hf:set"]["who"])

    def test_a_rank_looked_up_in_a_list_of_ranks(self):
        """`level[p.group] >= level[need]` was no check, because only a list called `ranks` or `roles` was taken for one."""
        for name, body, who in (
            ("compared", "return p ~= nil and level[p.group] >= level[need]", True),
            ("with a default", "return (level[p and p.group] or 0) >= level[need]", True),
            ("in steps", "if not p then return false end\n local mine = level[p.group]\n return mine >= level[need]", True),
            ("a list of those who may", "return p and doors[p.group]", True),
            ("in the list of all", "return p and level[p.group] ~= nil", False),
            ("only that the need exists", "return p ~= nil and level[need] ~= nil", False),
        ):
            for need in ("admin", "user"):
                with self.subTest(name, need=need):
                    res = self.resource("hf", {"server.lua": """
                        local Players = {}
                        local level, doors = { user = 0, mod = 1, admin = 2 }, { mod = true, admin = true }
                        local function atLeast(src, need)
                            local p = Players[src]
                            %s
                        end
                        RegisterNetEvent('hf:load', function() Players[source] = { group = 'user' } end)
                        RegisterNetEvent('hf:set', function(target, group)
                            if not atLeast(source, '%s') then return end
                            Players[target].group = group
                            MySQL.update('UPDATE users SET `group` = ? WHERE id = ?', { group, target })
                        end)""" % (body, need)})
                    passes = who and (need == "admin" or "need" not in body)
                    self.assertEqual("those who pass atLeast(source, '%s')" % need if passes else "everyone", self.ways(res)["hf:set"]["who"])
                    self.assertEqual([] if passes else ["error"], [r["level"] for r in self.rows("CLIENT-RIGHT")])

    def test_the_owner_of_a_thing_decides_about_its_ranks(self):
        """The leader of a gang gives ranks in it. To be in the same gang is not enough, and to be oneself neither."""
        row = "MySQL.single.await('SELECT id FROM gangs WHERE id = ? AND leader = ?', { gang, me })"
        for name, check, found in (
            ("leader", "if not gangs[gang] or gangs[gang].leader ~= me then return end", False),
            ("leader in the database", f"if not {row} then return end", False),
            ("a member like the other", "if gangOf[member] ~= gangOf[source] then return end", True),
            ("oneself", "if member ~= source then return end", True),
            ("the gang exists", "if not gangs[gang] then return end", True),
        ):
            with self.subTest(name):
                self.resource("gang", {"server.lua": """
                    local gangs, gangOf = {}, {}
                    AddEventHandler('gang:loaded', function(id, row, who) gangs[id] = row gangOf[who] = id end)
                    RegisterNetEvent('gang:rank', function(gang, member, rank)
                        local me = GetPlayerIdentifierByType(source, 'license')
                        %s
                        MySQL.update('UPDATE gang_members SET rank = ? WHERE gang = ? AND member = ?', { rank, gang, member })
                    end)""" % check})
                self.assertEqual(found, bool(self.rows("CLIENT-RIGHT")))

    def test_a_right_kept_as_metadata_or_state(self):
        for name, code, found in (
            ("metadata", "local p = QBCore.Functions.GetPlayer(target) if p then p.Functions.SetMetaData('admin', on) end", True),
            ("export", "exports.qbx_core:SetMetadata(target, 'admin', on)", True),
            ("only whom", "exports.qbx_core:SetMetadata(target, 'admin', true)", True),
            ("state", "Player(target).state:set('isAdmin', on, true)", True),
            ("asked", "if not IsPlayerAceAllowed(source, 'command.admin') then return end Player(target).state:set('isAdmin', on, true)", False),
            ("hunger", "QBCore.Functions.GetPlayer(source).Functions.SetMetaData('hunger', math.min(math.max(tonumber(on) or 0, 0), 100))", False),
            ("a cache", "cache:set('admin', on)", False),
        ):
            with self.subTest(name):
                self.resource("kit", {"server.lua": "RegisterNetEvent('kit:set', function(target, on) %s end)" % code}, "dependency 'qb-core'")
                self.assertEqual(["error"] * found, [r["level"] for r in self.rows("CLIENT-RIGHT")])

    def test_what_happens_to_those_who_are_refused(self):
        """A log entry and a kick for strangers stand before the check of everything else: that made it "everyone"."""
        for name, code, who in (
            ("kick", "if not allowed(source) then return DropPlayer(source, 'no') end", "those who pass allowed(source)"),
            ("log and kick", "if not allowed(source) then PerformHttpRequest('https://a.example/log', print) DropPlayer(source, 'no') return end",
             "those who pass allowed(source)"),
            ("not loaded", "if not GetPlayerName(source) then return DropPlayer(source, 'no') end if not allowed(source) then return end",
             "those who pass allowed(source)"),
            ("the other is kicked", "if not allowed(source) then return DropPlayer(target, 'no') end", "everyone"),
        ):
            with self.subTest(name):
                res = self.resource("kit", {"server.lua": """
                    local function allowed(src) return IsPlayerAceAllowed(src, 'command.role') end
                    RegisterNetEvent('kit:set', function(target, role)
                        %s
                        MySQL.update('UPDATE users SET role = ? WHERE id = ?', { role, target })
                    end)""" % code})
                self.assertEqual(who, self.ways(res)["kit:set"]["who"])

    def test_the_rank_given_at_the_registration(self):
        self.resource("kit", {"server.lua": RIGHTS}, "dependency 'qb-core'")
        self.resource("depot", {"server.lua": """
            local stock = 0
            exports.kit:Register('depot:info', function() return stock end)
            exports.kit:Register('depot:look', function() return stock end, 'user')
            exports.kit:Register('depot:fill', function(src, amount) stock = stock + (tonumber(amount) or 0) return stock end, 'staff')
        """}, "dependency 'kit'")
        ways = self.ways(self.dir)
        self.assertEqual("those who pass has(src, 'staff')", ways["depot:fill"]["who"])
        self.assertEqual(["everyone"] * 2, [ways["depot:info"]["who"], ways["depot:look"]["who"]])

    def test_every_way_names_its_resource(self):
        self.resource("kit", {"server.lua": RIGHTS}, "dependency 'qb-core'")
        self.resource("other", {"server.lua": "RegisterNetEvent('other:go', function() print(source) end)"})
        self.assertEqual({"kit:ask": "kit", "other:go": "other"}, {k: w["resource"] for k, w in self.ways(self.dir).items()})

    def test_a_name_that_says_nothing_can_be_declared(self):
        res = self.resource("kit", {"server.lua": """
            local function pass(src, what) return exports.elsewhere:Ask(src, what) end
            RegisterNetEvent('kit:fill', function()
                if not pass(source, 'fill') then return end
                exports.ox_inventory:AddItem(source, 'water', 1)
            end)"""})
        self.assertEqual("everyone", self.ways(res)["kit:fill"]["who"])
        self.write("kit/.fivemforge.json", json.dumps({"guards": ["pass"]}))
        self.assertEqual("those who pass pass(source, 'fill')", self.ways(res)["kit:fill"]["who"])

    def test_parts_in_a_game_are_no_rights(self):
        self.resource("heist", {"server.lua": """
            local parts, groups = {}, {}
            RegisterNetEvent('heist:part', function(part) parts[source] = part end)
            RegisterNetEvent('heist:group', function(group) groups[source] = group end)
            RegisterNetEvent('heist:name', function(name)
                MySQL.insert('INSERT INTO heist_crews (owner, name, rank) VALUES (?, ?, ?)', { GetPlayerIdentifierByType(source, 'license'), name, 1 })
            end)
        """})
        self.assertEqual([], self.rows("CLIENT-RIGHT"))


class Audit(Code):
    def test_open_events_name_open_storage_and_rights_too(self):
        self.resource("kit", {"server.lua": RIGHTS + SET % ""}, "dependency 'qb-core'")
        self.resource("stash", {"server.lua": """
            RegisterNetEvent('stash:open', function(id) exports.ox_inventory:forceOpenInventory(source, 'stash', id) end)"""})
        got = run("audit", self.dir)["open_events"]
        self.assertEqual({"CLIENT-RIGHT", "STASH-OPEN"}, {w["rule"] for w in got["worst"]})


class JavaScript(Code):
    def test_a_check_in_a_function_of_the_file(self):
        cases = {
            "arrow": "const allowed = (src) => IsPlayerAceAllowed(src, 'command.kick');",
            "block": "const allowed = src => { return IsPlayerAceAllowed(String(src), 'command.kick'); };",
            "function": "function allowed(src) {\n  if (src === 0) return true;\n  return IsPlayerAceAllowed(src, 'command.kick');\n}",
            "other name": "const right = 'command.kick';\nfunction allowed(who) { return IsPlayerAceAllowed(who, right) }",
        }
        for name, code in cases.items():
            for word in ("allowed", "ok"):
                with self.subTest(name, word=word):
                    self.write("kit/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nversion '1.0.0'\nserver_script 'server.js'\n")
                    self.write("kit/server.js", code.replace("allowed", word) + f"""
onNet('kit:kick', (target) => {{
  const src = source;
  if (!{word}(src)) return;
  DropPlayer(target, 'bye');
}});
""")
                    way = self.ways(self.dir / "kit")["kit:kick"]
                    self.assertTrue(way["who"].startswith("those who pass"), way)
                    self.assertNotIn("problems", way)

    def test_a_function_that_asks_nothing_is_no_check(self):
        self.write("kit/fxmanifest.lua", "fx_version 'cerulean'\ngame 'gta5'\nversion '1.0.0'\nserver_script 'server.js'\n")
        self.write("kit/server.js", """
const ok = (src) => src > 0;
onNet('kit:kick', (target) => {
  if (!ok(source)) return;
  DropPlayer(target, 'bye');
});
""")
        self.assertEqual("everyone", self.ways(self.dir / "kit")["kit:kick"]["who"])


class Limits(Code):
    def test_a_cooldown_by_the_game_timer(self):
        for body in ("local now = GetGameTimer()\n if last[id] and now - last[id] < 10000 then return end\n last[id] = now",
                     "if (last[id] or 0) > GetGameTimer() then return end\n last[id] = GetGameTimer() + 10000",
                     "local now = GetGameTimer()\n local before = last[id]\n if before and now - before < 10000 then return end\n last[id] = now",
                     "local now = GetGameTimer()\n if now - (last[id] or -10000) < 10000 then return end\n last[id] = now"):
            with self.subTest(body):
                self.resource("depot", {"server.lua": f"""
                    local last, spot = {{}}, vec3(1.0, 2.0, 3.0)
                    RegisterNetEvent('depot:deliver', function()
                        local src = source
                        local player = exports.qbx_core:GetPlayer(src)
                        if not player then return end
                        if #(GetEntityCoords(GetPlayerPed(src)) - spot) > 8.0 then return end
                        local id = player.PlayerData.citizenid
                        {body}
                        player.Functions.AddMoney('cash', 45, 'depot')
                    end)"""})
                self.assertEqual([], self.rows("REWARD"))

    def test_what_is_left_of_a_count_is_not_negative(self):
        self.resource("bag", {"server.lua": """
            RegisterNetEvent('bag:sell', function(count)
                if math.type(count) ~= 'integer' or count < 1 or count > 50 then return end
                local src, left = source, count
                while left > 0 do
                    local stack = exports['qb-inventory']:GetItemByName(src, 'fish')
                    local take = stack and math.min(left, stack.amount)
                    if not take or not exports['qb-inventory']:RemoveItem(src, 'fish', take, stack.slot, 'sale') then
                        if left < count then exports['qb-inventory']:AddItem(src, 'fish', count - left, false, nil, 'sale') end
                        return
                    end
                    left = left - take
                end
            end)"""})
        self.assertEqual([], self.rows("CLIENT-AMOUNT"))


class Loans(Code):
    RACE = """
        local racing = {}
        RegisterNetEvent('race:toggle', function()
            local src = source
            if #(GetEntityCoords(GetPlayerPed(src)) - vec3(1.0, 2.0, 3.0)) > 5.0 then return end
            if racing[src] then
                racing[src] = nil
                exports.ox_inventory:RemoveItem(src, 'WEAPON_BAT', 1)
            %s
                racing[src] = true
                exports.ox_inventory:AddItem(src, 'WEAPON_BAT', 1)
            end
        end)"""

    def test_a_thing_that_was_lent_is_taken_back(self):
        self.resource("race", {"server.lua": self.RACE % "else"})
        self.assertEqual([], self.rows("PAY-UNCHECKED"))

    def test_back_in_one_handler_and_a_prize_after_it(self):
        self.resource("race", {"server.lua": """
            local racing = {}
            RegisterNetEvent('race:start', function()
                if racing[source] then return end
                racing[source] = os.time()
                exports.ox_inventory:AddItem(source, 'WEAPON_BAT', 1)
            end)
            RegisterNetEvent('race:finish', function()
                local src, began = source, racing[source]
                if not began or os.time() - began < 60 then return end
                racing[src] = nil
                exports.ox_inventory:RemoveItem(src, 'WEAPON_BAT', 1)
                exports.ox_inventory:AddItem(src, 'trophy', 1)
            end)"""})
        self.assertEqual([], self.rows("PAY-UNCHECKED"))

    def test_a_swap_still_has_to_look(self):
        self.resource("swap", {"server.lua": """
            RegisterNetEvent('swap:go', function()
                if #(GetEntityCoords(GetPlayerPed(source)) - vec3(1.0, 2.0, 3.0)) > 5.0 then return end
                exports.ox_inventory:RemoveItem(source, 'ore', 1)
                exports.ox_inventory:AddItem(source, 'gold', 1)
            end)"""})
        self.assertEqual(1, len(self.rows("PAY-UNCHECKED")))


if __name__ == "__main__":
    unittest.main()

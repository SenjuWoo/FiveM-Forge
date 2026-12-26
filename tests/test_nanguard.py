"""CLIENT-NAN behind the project's own dispatcher: which checks in front of a handler turn NaN away."""
import sys
import unittest

from support import ROOT, Temp, run

sys.path.insert(0, str(ROOT / "src"))

HEAD = """local handlers, wallet = {}, {}
local function register(name, fn) handlers[name] = fn end
local function clean(v) if type(v) == 'number' then return v == v and math.abs(v) ~= math.huge end return true end
local function anyBad(t) for _, v in pairs(t) do if v ~= v then return true end end return false end
local function limit(s) return (wallet_max or math.huge) > s end
local M = {}
function M.zero(v) if v ~= v then return 0 end return v end
"""
TAIL = """
register('withdraw', function(src, amount)
  amount = tonumber(amount)
  if not amount or amount <= 0 or amount > 5000 then return end
  if wallet[src] < amount then return end
  wallet[src] = wallet[src] - amount
end)
"""
CALL = "\n  if handlers[name] then handlers[name](src, table.unpack(args)) end\n"
LOOP = "for i = 1, #args do local v = args[i] "

GUARDED = {
    "self comparison": "for i = 1, #args do if args[i] ~= args[i] then return end end" + CALL,
    "through a local": LOOP + "if type(v) == 'number' and v ~= v then return end end" + CALL,
    "ipairs and not ==": "for _, v in ipairs(args) do if not (v == v) then return end end" + CALL,
    "helper for one value": LOOP + "if not clean(v) then return end end" + CALL,
    "helper for the list": "if anyBad(args) then return end" + CALL,
    "a flag": "local bad = false for _, v in pairs(args) do if v ~= v then bad = true break end end if bad then return end" + CALL,
    "the call inside the check": "if not anyBad(args) then handlers[name](src, table.unpack(args)) end",
    "values replaced": "for i = 1, #args do args[i] = M.zero(args[i]) end" + CALL,
    "the one that counts": "local a = args[1] if a ~= a then return end" + CALL,
    "backwards": "for i = #args, 1, -1 do if args[i] ~= args[i] then return end end" + CALL,
    "from below": "for i = 0, #args do if args[i] ~= args[i] then return end end" + CALL,
    "select": "for i = 1, select('#', ...) do local v = select(i, ...) if v ~= v then return end end handlers[name](src, ...)",
    "pcall": "if anyBad(args) then return end local ok = pcall(handlers[name], src, table.unpack(args))",
}
OPEN = {
    "nothing": CALL,
    "only infinity": "for i = 1, #args do if args[i] == math.huge then return end end" + CALL,
    "only above infinity": LOOP + "if type(v) == 'number' and v >= math.huge then return end end" + CALL,
    "infinity of something else": "if wallet[src] == math.huge then return end" + CALL,
    "the name": "if name ~= name then return end" + CALL,
    "the sender": "if src ~= src then return end" + CALL,
    "wrong way round": "local a = args[1] if a == a then return end" + CALL,
    "another argument": "local a = args[2] if a ~= a then return end" + CALL,
    "another table": "for _, w in pairs(wallet) do if w ~= w then return end end" + CALL,
    "strings only": LOOP + "if type(v) == 'string' and v ~= v then return end end" + CALL,
    "for some players": "if IsPlayerAceAllowed(src, 'x') then for i = 1, #args do if args[i] ~= args[i] then return end end end" + CALL,
    "too late": CALL + "for i = 1, #args do if args[i] ~= args[i] then return end end",
    "helper with infinity in it": "if not limit(src) then return end" + CALL,
    "from the second on": "for i = 2, #args do if args[i] ~= args[i] then return end end" + CALL,
    "backwards to the second": "for i = #args, 2, -1 do if args[i] ~= args[i] then return end end" + CALL,
    "the last one": "for i = #args, #args do if args[i] ~= args[i] then return end end" + CALL,
    "every second one": "for i = 0, #args, 2 do if args[i] ~= args[i] then return end end" + CALL,
    "leaves the loop only": "for _, v in pairs(args) do if v ~= v then break end end" + CALL,
}


class Guards(Temp):
    def reported(self, name: str, body: str) -> bool:
        text = f"{HEAD}RegisterNetEvent('bank:call', function(name, ...)\n  local src = source\n  local args = {{ ... }}\n  {body}\nend){TAIL}"
        return any(f["rule"] == "CLIENT-NAN" for f in run("check", self.resource(name.replace(" ", "_"), {"server.lua": text}))["findings"])

    def test_checks_that_turn_nan_away(self):
        for name, body in GUARDED.items():
            with self.subTest(name):
                self.assertFalse(self.reported(name, body))

    def test_checks_that_do_not(self):
        for name, body in OPEN.items():
            with self.subTest(name):
                self.assertTrue(self.reported(name, body))


if __name__ == "__main__":
    unittest.main()

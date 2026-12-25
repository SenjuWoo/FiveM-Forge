-- Numbers, texts, vectors, time: what the VM and its libraries answer.
local function each(prefix, rows)
    for _, row in ipairs(rows) do case(prefix .. ': ' .. row, load(('local out = table.pack(%s) return table.unpack(out, 1, out.n)'):format(row), '=row', 't')) end
end

each('number', {
    'tostring(1.0), tostring(1e15), tostring(1e16), tostring(1e100), tostring(0.1), tostring(0.1 + 0.2), tostring(-0.0), tostring(100 / 3)',
    'tostring(1/0), tostring(-1/0), tostring(math.pi), tostring(2^53), tostring(2^63), tostring(123456789012.5)',
    '3 // 2, -7 // 2, 7 // -2, -7 % 3, 7 % -3, -7.5 % 2, 3.0 // 0, 3 / 2, 4 / 2, 2 ^ 2, 7 // 2.0',
    '3 // 0', '3 % 0', '3.0 % 0', '1.5 | 0', '"a" | 0', '"3" | 0', '2.0 | 1', '1 << 63, 1 << 64, 1 >> 1, -1 >> 1, ~0, 5 ~ 3',
    'math.maxinteger + 1 == math.mininteger, math.abs(math.mininteger), math.ult(1, -1)',
    'math.floor(2.5), math.floor(-2.5), math.ceil(2.5), math.floor(1e300), math.type(math.floor(2.0)), math.fmod(-7, 3), math.modf(3.7), math.modf(-3.7)',
    'math.tointeger(2.0), math.tointeger("8"), math.tointeger(2.5), math.tointeger("x"), math.type("1"), math.type(1.0)',
    'tonumber("0x10"), tonumber("1e2"), tonumber(" 12 "), tonumber("12a"), tonumber(""), tonumber("z", 36), tonumber("8", 8), tonumber("0b1"), tonumber("1_000"), tonumber("0x1p4")',
    'tonumber(nil)', 'tonumber()', 'tonumber("10", 99)', 'tonumber({})',
    '"10" + 5, "0x10" + 0, "3.0" + 1, "1e1" * 1, 10 .. "", 1.0 .. ""', '10 == "10", 0 == -0, 1 == 1.0, 0/0 == 0/0',
    '1 < "2"', '{} < {}', 'nil .. "x"', '{} .. "x"', 'true .. "x"', '"a" + 1', 'nil + 1', '-{}', '#5', 'math.max()', 'math.max(1, 2.5, 2), math.min(3, 1.0)',
    'math.random(0) ~= nil, math.random(5) <= 5, math.random() < 1', 'math.random(2, 1)', 'math.random(-5)', 'math.floor("x")', 'math.sqrt(-1) ~= math.sqrt(-1)', 'math.floor(nil)',
    'math.clamp and math.clamp(5, 1, 3), math.round and math.round(2.5), math.sign and math.sign(-3), math.lerp and math.lerp(1, 3, 0.5)',
})

each('text', {
    '("%d"):format(3.0)', '("%d"):format(3.5)', '("%d"):format("7")', '("%d"):format("x")', '("%d"):format(nil)', '("%5.2f|%-5s|%05d|%+d|%x|%X|%o|%c|%e|%g|%i"):format(3.14159, "a", 42, 5, 255, 255, 8, 65, 12345.678, 0.0001, 7)',
    '("%s %s %s"):format(nil, true, 1.0)', '("%s"):format()', '("%q %q %q"):format("a\\n\\0b", 1, 0.5)', '("%q"):format({})', '("%x"):format(-1)', '("%y"):format(1)', '("%"):format(1)', '("%.3s|%10.3s"):format("abcdef", "abcdef")', '("%a"):format(1)',
    '("%.0f %.1f %.2f %.14g"):format(2.5, 0.25, 1.005, 0.1)', '("%5s%%"):format(5)', '("abc"):rep(3, "-"), ("x"):rep(0), ("x"):rep(-1)',
    '("hello"):sub(2, -2), ("hello"):sub(-3), ("hello"):sub(10), ("hello"):sub(0, 2), ("hello"):sub(3, 2)', '("hello"):find("l"), ("hello"):find("xyz"), ("hello"):find("l", -2), ("hello"):find("", 10), ("a.b"):find(".", 1, true)',
    '("hello world"):match("^(%w+) (%w+)$")', '("key = value"):match("^(%w+)%s*=%s*(%w+)$")', '("THE (quick) fox"):find("%((%a+)%)")', '("hello"):match("()ll()")', '("x"):match("(")', '("x"):match("[a")', '("x"):match("%")', '("x"):gsub("x", "%2")', '("x"):gsub("x", "%")',
    '("hello"):gsub("l", "L"), ("hello"):gsub("l", "L", 1), ("abc"):gsub("%w", "%0%0"), ("abc"):gsub("", "-")', '("$name is $age"):gsub("%$(%w+)", { name = "Ann", age = 5 })', '("abc"):gsub("%w", function(c) if c == "b" then return "X" end end)',
    '("THE END"):lower(), ("grüße"):upper(), ("abc"):reverse(), ("abc"):len(), ("abc"):byte(1, -1)', 'string.char(72, 105), string.char(), string.char(256)', '("one two"):gsub("%f[%w]%w+", string.upper)',
    'utf8.char(228, 8364, 128512), utf8.len("grüße"), utf8.len("\\xff"), utf8.codepoint("ü", 1), utf8.offset("aüb", 3)', 'utf8.codepoint("\\xff")',
    'string.pack("<i4", 5), string.unpack("<i4", "\\5\\0\\0\\0"), string.packsize("i4i8")', 'string.unpack("<i4", "x")', '("a,b,,c"):gmatch("([^,]*)")()',
    '"a" < "b", "a" < "B", "Z" < "a", "" < "a", "10" < "9"', '("x"):nothing()', '("x").y', '#"grüße", "\\u{fc}", "\\x41\\65"',
    'tostring(nil), tostring(true), tostring("x")', 'tostring()', 'type()', '("%s"):format(setmetatable({}, { __tostring = function() return "own" end }))', 'tostring(setmetatable({}, { __tostring = function() return 5 end }))',
    'string.format("%s", setmetatable({}, { __name = "My.Type" })):match("^My.Type: ") ~= nil', '("a b"):split(" ")', 'string.trim and (" a "):trim()',
})

each('table', {
    'table.concat({ 1, "a", 2.5 }, "-"), table.concat({}), table.concat({ 1, 2, 3 }, ",", 2, 3)', 'table.concat({ 1, {}, 3 })', 'table.concat({ 1, nil, 3 }, ",", 1, 3)', 'table.concat({ true })',
    'table.unpack({ 1, 2, nil, 4 }, 1, 4)', 'select("#", table.unpack({}, 1, 3))', 'table.unpack({}, 1, 1e8)', 'select(-1, 1, 2, 3)', 'select(2, "a", "b", "c")', 'select(0)', 'select("#"), select("#", nil, nil)',
    'table.pack(1, nil, 3).n, table.pack().n', 'table.insert({ 1 }, 5, 2)', 'table.insert({}, 1, 2, 3)', 'table.insert(nil, 1)', 'table.remove({}), table.remove({ 1, 2 }), table.remove({ 1, 2 }, 1)', 'table.remove({ 1 }, 5)',
    'table.sort({ 3, "a", 1 })', 'table.move({ 1, 2, 3 }, 1, 3, 2)', 'table.type and table.type({}), table.type and table.type({ 1 }), table.type and table.type({ a = 1 }), table.type and table.type({ 1, a = 1 })',
    'next({}), next({ 5 }), rawlen({ 1, 2 }), rawequal("a", "a"), rawget({ a = 1 }, "a")', 'next({}, "x")', 'ipairs()', 'ipairs(nil)', 'pairs(nil)', 'setmetatable(1, {})', 'setmetatable({}, 1)', 'setmetatable(setmetatable({}, { __metatable = "locked" }), {})',
    'getmetatable("").__index == string, getmetatable(setmetatable({}, { __metatable = "locked" }))', 'table.wipe and table.wipe({ 1 }), table.clone and table.clone({ 1, a = { 2 } })', 'table.create and #table.create(5, 1)', 'table.contains, table.find, table.unpack ~= nil, unpack, table.getn, table.maxn',
})

case('table: sort with a bad order function', function()
    local t = {}
    for i = 1, 50 do t[i] = i % 7 end
    return try(table.sort, t, function() return true end)
end)
case('table: sort keeps to the function', function()
    local t = { 5, 3, 9, 1 }
    table.sort(t, function(a, b) return a > b end)
    return t
end)

each('vector', {
    'tostring(vector2(1, 2)), tostring(vector3(1.5, 0, -2)), tostring(vector4(0.1, 2, 3, 4)), tostring(quat(1, 0, 0, 0))', 'vector3(1, 2, 3) + vector3(1, 1, 1), vector3(1, 2, 3) * 2, 2 * vector3(1, 2, 3), -vector3(1, 2, 3), vector3(4, 6, 8) / 2, vector3(1, 2, 3) - vector3(1, 1, 1)',
    '#(vector3(0, 0, 0) - vector3(3, 4, 0)), #vector2(3, 4), norm(vector3(0, 5, 0))', 'vector3(1, 2, 3).xy, vector3(1, 2, 3).zyx, vector4(1, 2, 3, 4).xyz, vector4(1, 2, 3, 4).w', 'vector3(1, 2, 3) == vector3(1, 2, 3), vector3(1, 2, 3) == vector3(1, 2, 4), vector3(1, 2, 3) == { 1, 2, 3 }',
    'vector3(1, 2, 3)[1], vector3(1, 2, 3)[3]', 'vector3(1, 2, 3)["x"]', 'vector3(1, 2, 3).r', 'vector3(1, 2, 3)[4]', 'vector3(1, 2, 3)[0]', 'vector3(1, 2, 3).name', 'vector3(1, 2)', 'vector3("1", 2, 3)', 'vector3(nil, 2, 3)', 'vector3(vector2(1, 2), 3), vector4(vector3(1, 2, 3), 4), vector3(1)', 'vec(1, 2), vec(1, 2, 3), vec(1, 2, 3, 4), vec3(1, 2, 3), vec2(1, 2), vec4(1, 2, 3, 4)',
    'type(vector3(1, 2, 3)), math.type(vector3(1, 2, 3).x), vector3(0.1, 0.2, 0.3).x == 0.1', 'table.unpack(vector3(1, 2, 3))', 'dot(vector3(1, 0, 0), vector3(0, 1, 0)), cross(vector3(1, 0, 0), vector3(0, 1, 0))', 'inv(quat(1, 0, 0, 0)), slerp(quat(1, 0, 0, 0), quat(1, 0, 0, 0), 0.5)',
    'quat(90, vector3(0, 0, 1)), quat(90, vector3(0, 0, 1)) * vector3(1, 0, 0)', 'vector3(1, 2, 3) + 1, vector3(1, 2, 3) + "x"', 'vector3(1, 2, 3) < vector3(2, 3, 4)', '("%s"):format(vector3(1, 2, 3)), "at " .. vector3(1, 2, 3)', 'vector3(1, 2, 3) + vector2(1, 2)', 'json.encode(vector3(1, 2, 3)), next({ [vector3(1, 2, 3)] = 1 })',
})
case('vector: a field cannot be set', function() local v = vector3(1, 2, 3) return try(function() v.x = 5 end), v end)
case('vector: as a table key', function() local t = { [vector3(1, 2, 3)] = 'x' } return t[vector3(1, 2, 3)] end)
case('vector: walked with pairs', function() local out = {} for k, v in pairs(vector3(1, 2, 3)) do out[#out + 1] = tostring(k) .. '=' .. tostring(v) end return out end)

-- GetHashKey belongs to the game server part and answers 0 in monitor mode; joaat and the backticks are the same function.
each('hash', { '`adder`, `ADDER`, `WEAPON_PISTOL`, `prop_a`, ``', 'joaat("adder"), joaat("ADDER"), joaat("weapon_pistol"), joaat("")', 'joaat("grüße"), `grüße`', 'joaat(nil)', 'joaat(5)', '`adder` & 0xFFFFFFFF, math.type(`adder`)' })

each('time', {
    'os.date("!%Y-%m-%d %H:%M:%S", 0), os.date("!%x %X %p %A %B %j", 86400 * 45)', 'os.date("!*t", 86400)', 'os.date("!%c", 0)', 'os.date("!%Y", 1.5)', 'os.date("%Ez", 0)', 'os.date("!%Q", 0)', 'os.date("!%Y", "x")', 'os.date("!%Y", -1)', 'os.date("!%G-%V %u %w %y %C %e %D %F %T %R %n %t %% %h %b %a %I %M %S %U %W", 1000000000)',
    'os.time({ year = 2026, month = 1, day = 1, hour = 12 }) - os.time({ year = 2025, month = 12, day = 31, hour = 12 })', 'os.time({ year = 2026 })', 'os.time({ year = 2026, month = 14, day = -3, hour = 0 }) - os.time({ year = 2027, month = 1, day = 28, hour = 0 })', 'math.type(os.time()), os.time() > 1700000000, type(os.clock()), os.difftime(5, 3)',
    'math.type(os.nanotime()), math.type(os.microtime()), math.type(os.deltatime(1, 2)), os.deltatime(5, 2)', 'math.type(GetGameTimer()), GetGameTimer() >= 0',
})

each('grammar', {
    '(function() local a = 5 a += 2 a *= 3 a -= 1 a /= 4 return a end)()', '(function() local a = 6 a ^= 3 a |= 8 a <<= 2 return a end)()', '(function() local t return t?.x, t?.x.y, t?[1], t?:m() end)()', '(function() local t = { f = function(...) return select("#", ...) end } return t.f?(1, 2), t?.g end)()',
    '(function() local t = { a = 1, b = 2 } local a, b in t return a, b end)()', '{ .a, .b = 2, ["c d"] }', '1 --[[ x ]] + 1 /* y */', '(function() for i, v in each({ 1 }) do return i, v end end)()', '(function() local log = "" do local _ <close> = defer(function() log = log .. "closed" end) log = log .. "in " end return log end)()',
    '(function() local x <const> = 5 return x end)()', '(function() goto done do return 1 end ::done:: return 2 end)()', '0x7fffffffffffffff, 0xffffffffffffffff, 1e2, 0x.8p1, 3., .5', '(function(...) local a, b = ... return b, a, select("#", ...) end)(1, 2, 3)',
})

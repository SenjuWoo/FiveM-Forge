-- Texts of errors, as code that catches them sees them.
local function code(text)
    return function()
        local fn, err = load(text, '=row', 't')
        if not fn then return 'no function', err end
        return try(fn)
    end
end

for _, text in ipairs({
    'error("x")', 'error("x", 0)', 'error("x", 2)', 'error()', 'error(nil)', 'error({ code = 1 })', 'error(5)', 'error(true)', 'assert(false)', 'assert(nil, "said")', 'assert(false, { 1 })', 'assert()', 'assert(1, 2)',
    'local t return t.x', 'return missing_table.x', 'local t = {} return t.a.b', 'local t = {} t.a.b = 1', 'local t = {} t[nil] = 1', 'local t = {} t[0/0] = 1', 'local t = {} return t[nil]', 'local up local function f() return up.x end return f()',
    'local f f()', 'local t = {} t.f()', 'local t = {} t:m()', 'missing_function()', 'return ("x")()', 'local s = "x" s.y.z = 1', 'return 1 + nil', 'local a = {} return a + 1', 'local a = "x" return a * 2', 'return 1 < nil', 'return {} <= {}', 'return "a" < 1',
    'return "a" .. nil', 'local t = {} return "a" .. t.name', 'return #nil', 'return -"x"', 'for i = 1, "x" do end', 'for i = 1, 10, 0 do end', 'for k in 5 do end', 'for k in pairs(nil) do end', 'for k in ipairs() do end', 'return setmetatable({}, { __index = function(_, k) error("no " .. k) end }).x',
    'local function f() return f() + 1 end return f()', 'string.rep("x", 1 << 40)', 'return ("x"):bad()', 'local a <close> = 5', 'coroutine.resume(nil)', 'coroutine.wrap(function() error("inside") end)()', 'coroutine.wrap(function() end)()', 'local c = coroutine.wrap(function() end) c() c()',
    'return select(2, coroutine.resume(coroutine.create(function() error("in co") end)))', 'return select(2, xpcall(error, function(m) return "handled " .. tostring(m) end, "x"))', 'return xpcall(5, print)', 'return pcall()', 'return pcall(nil)', 'return pcall(5)', 'return pcall(error)', 'return xpcall(function() end)',
    'local s = "x" local y = s.name.first', 'return math.floor({})', 'return ("x"):rep(1.5)', 'return tostring(nil) .. nil', 'local v = vector3(1,2,3) return v.name', 'return vector3(1,2,3) .. nil', 'SetConvar(nil, 1)', 'SetConvar()', 'GetConvar()', 'LoadResourceFile(nil)', 'return NotANative()', 'return NotANative', 'print(nil .. "x")',
}) do case('error: ' .. text, code(text)) end

for _, text in ipairs({
    'x =', 'x = = 1', 'if x then', 'for i = 1 do end', 'local function', 'return return', 'x + 1', '"open', '[[open', 'local x <bad> = 1', 'goto nowhere', '::a:: ::a::', 'break', 'local a <const> = 1 a = 2', 'end', 'f(', '{', 'x = }', 'local 5', 'x = 0x', "x = '\\q'", 'a.b:c = 1', 'x ~= 1', 'x != 1', 'a, b += 1', 'continue', 'x = 5 y = 6 z', '--[[ open',
    'local t = { 1 2 }', 'x = function() end end', 'return 1,', '\27Lua', 'a ?? b', 'x++',
}) do case('syntax: ' .. text, function() return load(text, '=row', 't') end) end

case('syntax: the name of the part', function()
    return select(2, load('x =', '@resource/file.lua')), select(2, load('x =', 'some text')), select(2, load('x =')), select(2, load('x =\ny', 'two\nlines'))
end)

case('load: with a table of its own', function() return load('y = 1 return x', '=row', 't', { x = 5 })(), rawget(_G, 'y') end)
case('load: a function that gives pieces', function()
    local parts, i = { 'return ', '1 + ', '2' }, 0
    return load(function() i = i + 1 return parts[i] end)()
end)
case('load: wrong arguments', function() return try(load, nil), try(load, 5), try(load, 'return 1', '=x', 'b') end)
case('load: compiled code', function() return pcall(function() return load(string.dump(function() return 7 end), '=dump', 'b')() end) end)

case('traceback: lines', function()
    local function inner() return debug.traceback('message', 1) end
    local rows = {}
    for line in inner():gmatch('[^\n]+') do rows[#rows + 1] = line end
    return rows[1], rows[2], rows[3]
end)
case('traceback: xpcall', function()
    local _, tb = xpcall(function() error('deep') end, debug.traceback)
    local rows = {}
    for line in tostring(tb):gmatch('[^\n]+') do rows[#rows + 1] = line end
    return rows[1], rows[2], rows[3]
end)
case('debug: getinfo', function()
    local i = debug.getinfo(1, 'Sl')
    return i.short_src, i.source, i.currentline, i.what, debug.getinfo(print, 'S').what
end)

-- Printed errors: the line and the stack the console shows. The names tell which one is which.
case('printed: error in a thread', function() CreateThread(function() error('expected: printed thread') end) Wait(100) return 'printed' end)
case('printed: error without a line', function() CreateThread(function() error('expected: printed plain', 0) end) Wait(100) return 'printed' end)
case('printed: error in a function of a thread', function()
    local function inner(t) return t.field.deeper end
    local function outer() local v = inner({}) return v end
    CreateThread(function() outer() end)
    Wait(100)
    return 'printed'
end)
case('printed: a table as error', function() CreateThread(function() error({ code = 5 }) end) Wait(100) return 'printed' end)
case('printed: a table that has a text as error', function()
    CreateThread(function() error(setmetatable({}, { __tostring = function() return 'expected: own text' end })) end)
    Wait(100)
    return 'printed'
end)
case('printed: nil as error', function() CreateThread(function() error() end) Wait(100) return 'printed' end)
case('printed: error in a timeout', function() SetTimeout(0, function() error('expected: printed timeout') end) Wait(200) return 'printed' end)
case('printed: error in an event', function()
    AddEventHandler('parity:printed', function() error('expected: printed event') end)
    TriggerEvent('parity:printed')
    return 'printed'
end)
case('printed: error in a command', function()
    RegisterCommand('parity_fails', function() error('expected: printed command') end, false)
    ExecuteCommand('parity_fails')
    Wait(100)
    return 'printed'
end)
case('printed: Await of a rejected promise in a thread', function()
    CreateThread(function() local p = promise.new() p:reject('expected: printed rejection') Citizen.Await(p) end)
    Wait(100)
    return 'printed'
end)
case('print: values', function()
    print(nil, true, 1, 1.0, 'text', 1e100)
    print()
    print('two\nlines')
    print('a\tb', vector3(1, 2, 3))
    Citizen.Trace('traced\n')
    local none, number, yes, list = try(Citizen.Trace, nil), try(Citizen.Trace, 5), try(Citizen.Trace, true), try(Citizen.Trace, {})
    Citizen.Trace('\n')
    return none, number, yes, list
end)

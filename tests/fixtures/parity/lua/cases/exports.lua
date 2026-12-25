local me = GetCurrentResourceName()

exports('echo', function(...) return ... end)
exports('count', function(...) return select('#', ...) end)
exports('shows', function(...) return shown(...) end)
exports('none', function() end)
exports('hole', function() return nil, 'reason' end)
exports('no', function() return false, 'reason' end)
exports('gap', function() return 1, nil, 3 end)
exports('tail', function() return 1, nil end)
exports('fails', function() error('expected: export') end)
exports('fails_plain', function() error('expected: plain export', 0) end)
exports('fails_table', function() error({ code = 3 }) end)
exports('fails_native', function() local t = nil return t.x end)
exports('waits', function(v) Wait(50) return v, 'after waiting' end)
exports('waits_fails', function() Wait(50) error('expected: export after a wait') end)
exports('gives_function', function(x) return function(y) return x + y end end)
exports('calls', function(fn, ...) return fn(...) end)
exports('gives_promise', function()
    local p = promise.new()
    SetTimeout(50, function() p:resolve('kept') end)
    return p
end)
exports('caller', function() return GetInvokingResource() end)
exports('with space:and.dots', function() return 'found' end)

for _, name in ipairs({ 'none', 'hole', 'no', 'gap', 'tail', 'fails', 'fails_plain', 'fails_table', 'fails_native', 'waits_fails', 'caller' }) do
    case('export: ' .. name, function() return exports[me][name](exports[me]) end)
end

case('export: waits', function() return exports[me]:waits('v') end)
case('export: a promise as result', function() return type(exports[me]:gives_promise()) end)
case('export: name with other characters', function() return exports[me]['with space:and.dots'](nil) end)

case('export: a missing one', function() return exports[me]:nothing_here() end)
case('export: of a missing resource', function() return exports['no-such-resource']:anything() end)
case('export: looking at a missing one', function() return type(exports['no-such-resource']), type(exports[me].nothing_here) end)

case('export: a dot loses the first argument', function() return exports[me].count(1, 2, 3), exports[me].count() end)
case('export: number of arguments', function()
    local e = exports[me]
    return e:count(), e:count(nil), e:count(1, nil), e:count(nil, 2), e:count(1, nil, 3), e:count(nil, nil, nil)
end)

local VALUES = {
    { 'integers', 0, 1, -1, 255, 65536, 2147483647, 2147483648, -2147483648, 4294967296, math.maxinteger, math.mininteger },
    { 'floats', 1.0, 0.1, -0.0, 1e300, 1.5, math.huge, 3.0 },
    { 'texts', '', 'x', 'with \0 zero', 'grüße', ('y'):rep(70000):sub(1, 40) },
    { 'booleans', true, false },
    { 'list', { 1, 2, 3 } },
    { 'list with a gap', { 1, nil, 3 } },
    { 'list from 2', { [2] = 'b', [3] = 'c' } },
    { 'list from 0', { [0] = 'a', 'b' } },
    { 'mixed', { 1, 2, name = 'x' } },
    { 'number as text key', { ['1'] = 'text', ['2'] = 'text' } },
    { 'boolean and float keys', { [true] = 1, [1.5] = 2 } },
    { 'nested', { a = { b = { c = {} } } } },
    { 'empty', {} },
    { 'vectors', vector2(1.5, 2), vector3(1, 2.25, 3), vector4(1, 2, 3, 4), quat(1, 0, 0, 0) },
    { 'table of vectors', { pos = vector3(1, 2, 3), { vector2(0, 1) } } },
    { 'big negative key', { [-1] = 'x' } },
}
for _, row in ipairs(VALUES) do
    case('export: carries ' .. row[1], function() return exports[me]:echo(table.unpack(row, 2, #row)) end)
end

case('export: a table is a copy', function()
    local t = { 1 }
    local same = exports[me]:echo(t)
    same[2] = 2
    return #t, #same
end)

case('export: a metatable stays behind', function()
    local t = setmetatable({ a = 1 }, { __index = { b = 2 } })
    local out = exports[me]:echo(t)
    return out, out.b
end)

case('export: a function comes back', function()
    local add = exports[me]:gives_function(5)
    return type(add), add(7), type(add) == 'table' and getmetatable(add) ~= nil
end)

case('export: a function goes there', function()
    return exports[me]:calls(function(a, b) return a .. b, nil, 'last' end, 'x', 'y')
end)

case('export: a function that waits goes there', function()
    return exports[me]:calls(function(a) Wait(50) return a, 'waited' end, 'x')
end)

case('export: a function that fails goes there', function()
    return exports[me]:calls(function() error('expected: in a callback') end)
end)

case('export: a function inside a table', function()
    local t = exports[me]:echo({ run = function(v) return v * 2 end })
    return type(t.run), t.run(21)
end)

case('export: a thread cannot cross', function() return exports[me]:echo(coroutine.create(function() end)) end)

case('export: a table that holds itself', function()
    local t = {}
    t.me = t
    local out = try(function() return exports[me]:echo(t) end)
    return out:sub(1, 5)
end)

case('export: defined again', function()
    exports('again', function() return 'old' end)
    exports('again', function() return 'new' end)
    return exports[me]:again()
end)

case('export: a hundred at once', function()
    local sum = 0
    for i = 1, 100 do sum = sum + exports[me]:echo(i) end
    return sum
end)

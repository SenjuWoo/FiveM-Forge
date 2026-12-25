-- The Lua side of the same resource: what crosses between the two languages.
local function kind(v) return type(v) == 'number' and math.type(v) or type(v) end
local function row(...)
    local out = {}
    for i = 1, select('#', ...) do
        local v = select(i, ...)
        out[i] = kind(v) .. ' ' .. (type(v) == 'table' and json.encode(v, { sort_keys = true }) or tostring(v))
    end
    return ('%d: %s'):format(select('#', ...), table.concat(out, ' | '))
end

exports('luaShows', function(...) return row(...) end)
exports('luaMany', function() return 1, nil, 3 end)
exports('luaHole', function() return nil, 'reason' end)
exports('luaNone', function() end)
exports('luaTypes', function()
    return { int = 1, float = 1.0, half = 0.5, big = 2 ^ 53, list = { 1, 2 }, empty = {}, map = { ['1'] = 'a' }, from2 = { [2] = 'b' }, pos = vector3(1.0, 2.0, 3.0) }
end)
exports('luaWaits', function(v) Wait(50) return v, 'second' end)
exports('luaFails', function() error('expected: lua export') end)
exports('luaCalls', function(fn, ...) return row(fn(...)) end)
exports('luaAsks', function(name, ...) return row(exports[GetCurrentResourceName()][name](nil, ...)) end)
exports('luaTries', function(name, ...)
    local ok, err = pcall(exports[GetCurrentResourceName()][name], nil, ...)
    return ok, (tostring(err):gsub('%^%d', ''))
end)
AddEventHandler('parity:toLua', function(...) TriggerEvent('parity:fromLua', row(...)) end)
RegisterCommand('parity_ask_js', function()
    TriggerEvent('parity:toJs', 1, 1.0, nil, 'x', { 1, 2 }, { a = 1 }, vector3(1, 2, 3), true, nil)
end, false)

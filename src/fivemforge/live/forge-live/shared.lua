Live = {}

-- A value as plain JSON data: vectors as { x, y, z }, functions by name, depth and size limited.
local function plain(v, depth, budget)
    local kind = type(v)
    if kind == 'nil' or kind == 'boolean' then return v end
    if kind == 'number' then
        if v ~= v or v == math.huge or v == -math.huge then return tostring(v) end
        return v
    end
    if kind == 'string' then
        if #v > 4000 then return v:sub(1, 4000) .. ('... (%d characters)'):format(#v) end
        return v
    end
    if kind == 'vector2' or kind == 'vector3' or kind == 'vector4' or kind == 'quat' then
        local out = { x = v.x, y = v.y }
        if kind ~= 'vector2' then out.z = v.z end
        if kind == 'vector4' or kind == 'quat' then out.w = v.w end
        return out
    end
    if kind ~= 'table' then return '<' .. kind .. '>' end
    if depth <= 0 then return '<table>' end

    local out, list = {}, #v > 0
    for k in pairs(v) do
        if math.type(k) ~= 'integer' or k < 1 or k > #v then list = false break end
    end
    for k, x in pairs(v) do
        budget.left = budget.left - 1
        if budget.left < 0 then
            if not list then out['...'] = 'cut' end
            break
        end
        out[list and k or tostring(k)] = plain(x, depth - 1, budget)
    end
    return out
end

function Live.plain(v)
    return plain(v, 6, { left = 1500 })
end

-- Runs Lua text: an expression or statements. Returns { values = {...}, printed = {...} } or { error = text }.
function Live.run(code)
    local printed = {}
    local env = setmetatable({
        print = function(...)
            local parts = table.pack(...)
            for i = 1, parts.n do parts[i] = tostring(parts[i]) end
            if #printed < 200 then printed[#printed + 1] = table.concat(parts, ' ') end
            print(...)
        end,
    }, { __index = _G, __newindex = _G })

    local fn = load('return ' .. code, '=live', 't', env)
    if not fn then
        local err
        fn, err = load(code, '=live', 't', env)
        if not fn then return { error = err } end
    end

    local r = table.pack(xpcall(fn, function(e) return debug.traceback(tostring(e), 2) end))
    if not r[1] then return { error = tostring(r[2]), printed = printed } end
    local values = {}
    for i = 2, r.n do
        local v = Live.plain(r[i])
        if v == nil then v = json.null or 'nil' end
        values[i - 1] = v
    end
    return { values = values, printed = printed }
end

function Live.round(v, digits)
    local f = 10 ^ (digits or 2)
    return math.floor(v * f + 0.5) / f
end

function Live.pos(v)
    return { x = Live.round(v.x), y = Live.round(v.y), z = Live.round(v.z) }
end

-- Values JSON has no word for, sent as { ["$"] = "nan" }.
local SPECIAL = { ['nan'] = 0 / 0, ['inf'] = math.huge, ['-inf'] = -math.huge, ['big'] = 9007199254740993, ['long'] = ('A'):rep(20000) }

function Live.value(v)
    if type(v) == 'table' and v['$'] then return SPECIAL[v['$']] end
    return v
end

-- ---- things placed by hand ------------------------------------------------------------------------------------------------

Live.LIMIT = 200
local KINDS = { prop = 0, ped = 0, vehicle = 0, hide = 0, spot = 0, sphere = 1, zone = 3 } -- how many numbers its size has

function Live.check(ok, why)
    if not ok then error(why, 0) end
end

local check = Live.check

local function numbers(v, count, low, high, why)
    check(type(v) == 'table' and #v == count, why)
    local out = {}
    for i = 1, count do
        check(type(v[i]) == 'number' and v[i] >= low and v[i] <= high, why) -- NaN fails both
        out[i] = v[i] + 0.0
    end
    return out
end

-- One thing with nothing in it that was not asked for: what comes in over the network or out of a file goes through here.
function Live.row(r)
    check(type(r) == 'table', 'invalid prop entry')
    local kind = r.kind or 'prop'
    local size = KINDS[kind]
    check(size, 'unknown kind; prop, ped, vehicle, zone, sphere, spot or hide')
    local out = { kind = kind, at = numbers(r.at, 3, -50000, 50000, 'invalid coordinate'), rot = numbers(r.rot or { 0, 0, 0 }, 3, -360, 360, 'invalid rotation') }
    if size > 0 then
        out.size = numbers(r.size, size, 0.01, 1000, kind == 'zone' and 'a zone needs three sizes from 0.01 to 1000' or 'a sphere needs a radius from 0.01 to 1000')
    end
    if kind == 'zone' or kind == 'sphere' or kind == 'spot' then
        check(r.model == nil, 'a ' .. kind .. ' has no model')
    else
        check(type(r.model) == 'string' and #r.model <= 64 and r.model:match('^[%w_-]+$'), 'invalid prop name')
        out.model = r.model
    end
    if r.name ~= nil then
        check(type(r.name) == 'string' and #r.name <= 40 and r.name:match('^[%w_ -]+$'), 'a name has letters, digits, blanks, _ and -, up to 40')
        out.name = r.name
    end
    return out
end

local function plainNumber(v)
    return (('%.4f'):format(v):gsub('0+$', ''):gsub('%.$', '.0'))
end

-- The line for a script, in the words ox_lib and most configs use.
function Live.lua(d)
    local at, parts = {}, {}
    for i = 1, 3 do at[i] = plainNumber(d.at[i]) end
    local xyz = table.concat(at, ', ')
    if d.name then parts[#parts + 1] = ("name = '%s'"):format(d.name) end
    if d.model then parts[#parts + 1] = ("model = '%s'"):format(d.model) end
    if d.kind == 'ped' or d.kind == 'vehicle' or d.kind == 'spot' then
        parts[#parts + 1] = ('coords = vector4(%s, %s)'):format(xyz, plainNumber(d.rot[3] % 360))
    else
        parts[#parts + 1] = ('coords = vector3(%s)'):format(xyz)
    end
    if d.kind == 'zone' then
        parts[#parts + 1] = ('size = vector3(%s, %s, %s)'):format(plainNumber(d.size[1]), plainNumber(d.size[2]), plainNumber(d.size[3]))
        parts[#parts + 1] = 'rotation = ' .. plainNumber(d.rot[3] % 360)
    elseif d.kind == 'sphere' then
        parts[#parts + 1] = 'radius = ' .. plainNumber(d.size[1])
    elseif d.kind == 'prop' then
        parts[#parts + 1] = ('rotation = vector3(%s, %s, %s)'):format(plainNumber(d.rot[1]), plainNumber(d.rot[2]), plainNumber(d.rot[3]))
    end
    return '{ ' .. table.concat(parts, ', ') .. ' }'
end

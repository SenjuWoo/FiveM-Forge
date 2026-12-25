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

-- Prints one line per case, `P|<name>|<result>`, the same text for the same value in every engine.
-- A case returns values, or raises an error, which is a result too. Cases run one after the other and may wait.
local cases = {}

---@param name string
---@param fn function
function case(name, fn) cases[#cases + 1] = { name = name, fn = fn } end

local function text(s)
    return (s:gsub('[%c\128-\255^|\\"]', function(c) return ('\\x%02X'):format(c:byte()) end))
end

local function short(s)
    if #s <= 700 then return s end
    return ('%s... (%d characters, hash %d)'):format(s:sub(1, 200), #s, GetHashKey(s))
end

---@param v any
---@param depth integer?
---@return string
function show(v, depth)
    depth = depth or 0
    local kind = type(v)
    if kind == 'number' then
        if math.type(v) == 'integer' then return ('%d'):format(v) end
        if v ~= v then return 'nan' end
        return ('%.17g'):format(v) .. 'f'
    elseif kind == 'string' then return '"' .. text(v) .. '"'
    elseif kind == 'vector2' then return ('vector2(%.9g, %.9g)'):format(v.x, v.y)
    elseif kind == 'vector3' then return ('vector3(%.9g, %.9g, %.9g)'):format(v.x, v.y, v.z)
    elseif kind == 'vector4' or kind == 'quat' then return ('%s(%.9g, %.9g, %.9g, %.9g)'):format(kind, v.x, v.y, v.z, v.w)
    elseif kind ~= 'table' then return kind == 'nil' and 'nil' or kind == 'boolean' and tostring(v) or '<' .. kind .. '>' end
    if rawget(v, '__cfx_functionReference') then return '<function reference>' end
    if depth > 5 then return '{...}' end
    local rows, n = {}, 0
    while rawget(v, n + 1) ~= nil do
        n = n + 1
        rows[n] = show(rawget(v, n), depth + 1)
    end
    local rest = {}
    for k, x in next, v do
        if not (math.type(k) == 'integer' and k >= 1 and k <= n) then
            rest[#rest + 1] = '[' .. show(k, depth + 1) .. '] = ' .. show(x, depth + 1)
        end
    end
    table.sort(rest)
    for _, row in ipairs(rest) do rows[#rows + 1] = row end
    return '{' .. table.concat(rows, ', ') .. '}' .. (getmetatable(v) and '<metatable>' or '')
end

---@param ... any
---@return string
function shown(...)
    local out = {}
    for i = 1, select('#', ...) do out[i] = show((select(i, ...))) end
    return #out == 0 and 'nothing' or table.concat(out, ', ')
end

-- What a function does: its results, or `error` and the message. Addresses in messages differ from run to run.
---@param fn function
---@param ... any
---@return string
function try(fn, ...)
    local out = table.pack(pcall(fn, ...))
    if out[1] then return shown(table.unpack(out, 2, out.n)) end
    local message = type(out[2]) == 'string' and out[2]:gsub('0x%x+', '0x?') or out[2]
    return 'error ' .. show(message)
end

CreateThread(function()
    Wait(0)
    for i, c in ipairs(cases) do
        Citizen.Trace(('P|%s|%s\n'):format(text(c.name), short(try(c.fn))))
        if i % 25 == 0 then Wait(0) end
    end
    Citizen.Trace('P|end|' .. #cases .. '\n@@forge done\n')
end)

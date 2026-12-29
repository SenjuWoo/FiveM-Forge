-- What scripts and admins change on the signs. Everybody sees it at once, and it is still there after a restart.
local MOST <const> = { title = 40, sub = 60, text = 240, note = 80, icon = 40, image = 160 } -- characters
local ROWS <const> = 14

local changed = json.decode(GetResourceKvpString('signs') or '{}') or {} ---@type table<string, table>

---@param value any
---@param most integer
---@return string
local function short(value, most)
    value = tostring(value)
    local over = utf8.len(value) and utf8.offset(value, most + 1)
    return over and value:sub(1, over - 1) or value
end

---@param id string
local function publish(id)
    SetResourceKvp('signs', json.encode(changed))
    GlobalState['{{name}}:' .. id] = changed[id]
end

---Changes a sign for everybody. What is not named stays as it is, `false` takes it away.
---   exports['{{name}}']:set('prices', { rows = { { 'Coffee', '$5' }, { 'Soup', 'sold out', 'bad' } }, note = false })
---@param id string
---@param what { title: string|false?, sub: string|false?, text: string|false?, note: string|false?, icon: string|false?, image: string|false?, rows: table[]|false? }
---@return boolean ok false when there is no such sign
local function set(id, what)
    if not Config.Signs[id] or type(what) ~= 'table' then return false end

    local now = changed[id] or {}
    for field, most in pairs(MOST) do
        if what[field] == false then now[field] = false
        elseif what[field] ~= nil then now[field] = short(what[field], most) end
    end
    if what.rows == false then now.rows = false
    elseif type(what.rows) == 'table' then
        now.rows = {}
        for i = 1, math.min(#what.rows, ROWS) do
            local row = what.rows[i]
            now.rows[i] = { short(row[1], 40), short(row[2] or '', 24), row[3] }
        end
    end
    changed[id] = now
    publish(id)
    return true
end
exports('set', set)

---Gives a sign back what the config says.
---@param id string
---@return boolean ok
local function reset(id)
    if not Config.Signs[id] then return false end
    changed[id] = nil
    publish(id)
    return true
end
exports('reset', reset)

for id in pairs(changed) do GlobalState['{{name}}:' .. id] = changed[id] end

-- /{{ident}} <id> title|sub|text|note <words>, without words to take it away, and /{{ident}} <id> reset.
-- Who may use it says server.cfg: add_ace group.admin command.{{ident}} allow
RegisterCommand('{{ident}}', function(src, args)
    local id, field = args[1], args[2]
    local words = table.concat(args, ' ', 3)
    local ok = false
    if field == 'reset' then ok = reset(id)
    elseif field == 'title' or field == 'sub' or field == 'text' or field == 'note' then
        ok = set(id, { [field] = words ~= '' and words or false })
    end

    local answer = ok and locale('changed', id) or locale('usage', '{{ident}}', '{{ident}}')
    if src == 0 then return print(answer) end
    TriggerClientEvent('chat:addMessage', src, { args = { locale('title'), answer } })
end, true)

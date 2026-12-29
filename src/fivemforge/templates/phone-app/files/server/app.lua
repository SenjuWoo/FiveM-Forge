-- What every app needs: who asks, clean texts, a place to keep things, and one door for all questions of the page.
App = { actions = {} } ---@type table

---The one a player is saved under.
---@param src integer
---@return string?
function App.id(src)
--@if framework=standalone
    return GetPlayerIdentifierByType(src, 'license')
--@else
    return Framework.charId(src)
--@end
end

---@param src integer
---@return string
function App.name(src)
--@if framework=standalone
    return GetPlayerName(src)
--@else
    return Framework.charName(src) or GetPlayerName(src)
--@end
end

---The player with this id, when online.
---@param id string
---@return integer?
function App.online(id)
    for _, player in ipairs(GetPlayers()) do
        local src = tonumber(player) ---@cast src integer
        if App.id(src) == id then return src end
    end
end

---A text from a player: one line, not empty, not longer than allowed. Else nil.
---@param value any
---@param most integer characters
---@return string?
function App.text(value, most)
    if type(value) ~= 'string' or #value > most * 4 then return nil end
    value = value:gsub('[%c]+', ' '):match('^%s*(.-)%s*$')
    local length = utf8.len(value)
    return length and length > 0 and length <= most and value or nil
end

---@param key string
---@return table
function App.load(key) return json.decode(GetResourceKvpString(key) or '{}') or {} end

---@param key string
---@param value table
function App.save(key, value) SetResourceKvp(key, json.encode(value)) end

---Sends something to an open app without being asked. A player who has it closed sees the note.
---@param target integer a player, or -1
---@param action string
---@param data any
---@param note string?
function App.push(target, action, data, note) TriggerClientEvent('{{name}}:push', target, action, data, note) end

RegisterNetEvent('{{name}}:ask', function(id, what, data)
    local src = source
    local action = type(what) == 'string' and App.actions[what]
    if math.type(id) ~= 'integer' or not action then return end
    if not Guard.allow(src, 'ask', 3, 10) then return TriggerClientEvent('{{name}}:answer', src, id, { problem = 'slow_down' }) end
    if not App.id(src) then return TriggerClientEvent('{{name}}:answer', src, id, { problem = 'no_answer' }) end
    TriggerClientEvent('{{name}}:answer', src, id, action(src, type(data) == 'table' and data or {}))
end)

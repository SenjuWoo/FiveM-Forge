Statuses = {}

---@param character table
---@param name string
---@param value number
---@return boolean ok
---@return string? reason
function Statuses.set(character, name, value)
    if not Config.Statuses[name] then return false, 'unknown_status' end
    if value ~= value then return false, 'invalid_value' end -- nan

    character.statuses[name] = math.max(0, math.min(100, value))
    TriggerClientEvent('{{name}}:client:statuses', character.source, character.statuses, false)
    return true
end

CreateThread(function()
    while true do
        Wait(60000)
        for src, character in pairs(Session.all()) do
            for name, status in pairs(Config.Statuses) do
                character.statuses[name] = math.max(0, character.statuses[name] - status.perMinute)
            end
            TriggerClientEvent('{{name}}:client:statuses', src, character.statuses, true)
        end
    end
end)

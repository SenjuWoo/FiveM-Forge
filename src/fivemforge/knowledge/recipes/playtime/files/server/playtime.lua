-- Minutes every player has spent on this server.
--   Playtime.of(src) -> integer                exports['{{name}}']:getPlaytime(src)
-- Saved when a player leaves, every five minutes, before a restart by txAdmin and when the resource stops.
Playtime = {}

local SAVE_EVERY <const> = 5 * 60000

---@type table<integer, { key: string, minutes: number, since: integer }>
local online = {}

---@param src integer
local function start(src)
    local licence = GetPlayerIdentifierByType(src, 'license2') or GetPlayerIdentifierByType(src, 'license')
    if not licence or online[src] then return end

    local key = 'playtime:' .. licence
    online[src] = { key = key, minutes = GetResourceKvpFloat(key), since = GetGameTimer() }
end

---@param src integer
---@return integer minutes
function Playtime.of(src)
    local entry = online[src]
    return entry and math.floor(entry.minutes + (GetGameTimer() - entry.since) / 60000) or 0
end
exports('getPlaytime', Playtime.of)

---@param entry { key: string, minutes: number, since: integer }
local function save(entry)
    local now = GetGameTimer()
    entry.minutes, entry.since = entry.minutes + (now - entry.since) / 60000, now
    SetResourceKvpFloat(entry.key, entry.minutes)
end

local function saveAll()
    for _, entry in pairs(online) do save(entry) end
end

AddEventHandler('playerJoining', function() start(source) end)

AddEventHandler('playerDropped', function()
    if online[source] then save(online[source]) end
    online[source] = nil
end)

AddEventHandler('txAdmin:events:serverShuttingDown', saveAll)
AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then saveAll() end
end)

for _, src in ipairs(GetPlayers()) do start(tonumber(src)) end -- players who were here before a restart of this resource

RegisterCommand('playtime', function(src)
    if src == 0 then return end
    local minutes = Playtime.of(src)
    TriggerClientEvent('chat:addMessage', src, { args = { 'Play time', ('%d h %02d min'):format(minutes // 60, minutes % 60) } })
end, false)

CreateThread(function()
    while true do
        Wait(SAVE_EVERY)
        saveAll()
    end
end)

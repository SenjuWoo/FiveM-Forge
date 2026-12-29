-- Tells everyone who holds which prop, and brings two players together only when the second one agreed.
local STATE = '{{ident}}'
local REACH = 3.0 -- metres between the two

local emotes = {} ---@type table<string, table>
for _, emote in ipairs(Config.Emotes) do emotes[emote.id] = emote end

local asks = {} ---@type table<integer, { from: integer, id: string, till: integer }> by the player who was asked

RegisterNetEvent('{{name}}:prop', function(id)
    local src = source
    if id == false then
        if Player(src).state[STATE] then Player(src).state:set(STATE, nil, true) end
    elseif type(id) == 'string' and emotes[id] and emotes[id].prop and Guard.allow(src, 'prop', 2, 6) then
        Player(src).state:set(STATE, id, true)
    end
end)

---@param src integer
---@return integer? player the nearest one in reach
local function nearest(src)
    local here, bucket = GetEntityCoords(GetPlayerPed(src)), GetPlayerRoutingBucket(src)
    local best, distance = nil, REACH
    for _, id in ipairs(GetPlayers()) do
        local other = tonumber(id) --[[@as integer]]
        local ped = other ~= src and GetPlayerRoutingBucket(other) == bucket and GetPlayerPed(other) or 0
        local away = ped ~= 0 and #(GetEntityCoords(ped) - here) or REACH
        if away < distance then best, distance = other, away end
    end
    return best
end

RegisterNetEvent('{{name}}:ask', function(id)
    local src = source
    if type(id) ~= 'string' or not emotes[id] or not emotes[id].partner then return end
    if GetPlayerPed(src) == 0 or not Guard.allow(src, 'ask', 0.2, 3) then return end

    local other = nearest(src)
    if not other then return TriggerClientEvent('{{name}}:told', src, 'nobody') end

    asks[other] = { from = src, id = id, till = GetGameTimer() + Config.AskSeconds * 1000 }
    TriggerClientEvent('{{name}}:asked', other, Names.of(src), id)
    TriggerClientEvent('{{name}}:told', src, 'waiting')
end)

RegisterNetEvent('{{name}}:yes', function()
    local src = source
    local ask = asks[src]
    asks[src] = nil
    if not ask or GetGameTimer() > ask.till then return end

    local ped = GetPlayerPed(ask.from)
    if ped == 0 or not Guard.near(src, GetEntityCoords(ped), REACH + 1.0, GetPlayerRoutingBucket(ask.from)) then return end

    TriggerClientEvent('{{name}}:together', ask.from, ask.id)
    TriggerClientEvent('{{name}}:together', src, ask.id, ask.from)
end)

AddEventHandler('playerDropped', function()
    asks[source] = nil
end)

-- States outlive the resource: without this a restart would leave props in hands.
AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, player in ipairs(GetPlayers()) do Player(player).state:set(STATE, nil, true) end
end)

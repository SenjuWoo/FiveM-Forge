local BANK <const> = '{{sounds}}' -- made by `fivemforge audio sounds`
local SOUNDS = { [`{{weapon}}` & 0xFFFFFFFF] = '{{sound}}' } -- the event sends the hash without a sign
local REACH <const> = 8.0 -- metres between the two; more is no melee hit
local PAUSE <const> = 250 -- ms between two sounds of one player
local quietUntil = {}

-- The game of the attacker reports the hit, and a modified one reports what it likes: hence the reach and the pause.
AddEventHandler('weaponDamageEvent', function(sender, data)
    local sound = SOUNDS[(tonumber(data.weaponType) or 0) & 0xFFFFFFFF]
    local player = tonumber(sender)
    local ped = sound and player and GetPlayerPed(player) or 0
    if ped == 0 or GetGameTimer() < (quietUntil[player] or 0) or GetResourceState(BANK) ~= 'started' then return end

    local hit = NetworkGetEntityFromNetworkId((data.hitGlobalIds or {})[1] or data.hitGlobalId or 0)
    if hit == 0 or not DoesEntityExist(hit) or #(GetEntityCoords(ped) - GetEntityCoords(hit)) > REACH then return end
    quietUntil[player] = GetGameTimer() + PAUSE
    exports[BANK]:playOn(sound, hit)
end)

AddEventHandler('playerDropped', function() quietUntil[source] = nil end)

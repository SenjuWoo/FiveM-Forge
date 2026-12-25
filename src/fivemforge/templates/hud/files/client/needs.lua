-- Hunger, thirst and stress in percent, from whatever framework runs. Nothing here needs one: without it the values stay
-- away until a script sets them with exports['{{name}}']:set('hunger', 80).
---@type table<'hunger'|'thirst'|'stress', number?> hunger and thirst: 100 is full; stress: 0 is calm
Needs = {}

-- ESX: esx_status
AddEventHandler('esx_status:onTick', function(list)
    for _, status in ipairs(list) do
        if status.name == 'hunger' or status.name == 'thirst' or status.name == 'stress' then Needs[status.name] = status.percent end
    end
end)

-- ox_core counts hunger and thirst up from 0.
AddEventHandler('ox:statusTick', function(statuses)
    Needs.hunger = statuses.hunger and 100 - statuses.hunger
    Needs.thirst = statuses.thirst and 100 - statuses.thirst
    Needs.stress = statuses.stress
end)

-- QBCore and Qbox
local function fromMetadata(metadata)
    Needs.hunger, Needs.thirst, Needs.stress = metadata.hunger, metadata.thirst, metadata.stress
end

RegisterNetEvent('hud:client:UpdateNeeds', function(hunger, thirst)
    Needs.hunger, Needs.thirst = hunger, thirst
end)

RegisterNetEvent('hud:client:UpdateStress', function(stress)
    Needs.stress = stress
end)

RegisterNetEvent('QBCore:Player:SetPlayerData', function(player)
    if player.metadata then fromMetadata(player.metadata) end
end)

RegisterNetEvent('QBCore:Client:OnPlayerUpdated', function(key, value) -- qb-core since May 2026 sends single keys
    if key == 'metadata' then fromMetadata(value) elseif key == 'all' and value.metadata then fromMetadata(value.metadata) end
end)

for _, name in ipairs({ 'hunger', 'thirst', 'stress' }) do -- Qbox keeps them on the player as well, also after a restart of this script
    Needs[name] = LocalPlayer.state[name]
end

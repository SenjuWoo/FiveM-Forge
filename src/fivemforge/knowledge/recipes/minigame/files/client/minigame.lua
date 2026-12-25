RegisterNetEvent('{{name}}:minigame', function(id, stages, keys)
    local won = not lib.skillCheckActive() and lib.skillCheck(stages, keys)
    TriggerServerEvent('{{name}}:minigameResult', id, won == true)
end)

local function cancel()
    if lib.skillCheckActive() then lib.cancelSkillCheck() end
end

RegisterNetEvent('{{name}}:minigameCancel', cancel)
AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then cancel() end
end)

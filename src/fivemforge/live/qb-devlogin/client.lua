CreateThread(function()
    while not NetworkIsSessionStarted() do Wait(100) end
    exports.spawnmanager:setAutoSpawn(false)
    TriggerServerEvent('qb-devlogin:server:ready')
end)

RegisterNetEvent('qb-devlogin:client:spawn', function(spawn)
    spawn.model = `mp_m_freemode_01`
    exports.spawnmanager:spawnPlayer(spawn, function()
        SetPedDefaultComponentVariation(PlayerPedId())
        TriggerServerEvent('QBCore:Server:OnPlayerLoaded')
    end)
end)

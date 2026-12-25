local QBCore = exports['qb-core']:GetCoreObject()
-- Picks a placed bench up again.
RegisterNetEvent('bench:pickUp', function(benchType)
    local src = source
    local player = QBCore.Functions.GetPlayer(src)
    if not player then return end
    exports['qb-inventory']:AddItem(src, benchType, 1, false, false, 'bench:pickUp')
    TriggerClientEvent('QBCore:Notify', src, 'Picked up', 'success')
end)

local QBCore = exports['qb-core']:GetCoreObject()
local DEPOT = vector3(150.0, -3200.0, 5.9)
RegisterNetEvent('haul:paySlip', function(drops)
    local src = source
    local player = QBCore.Functions.GetPlayer(src)
    if not player then return end
    if #(GetEntityCoords(GetPlayerPed(src)) - DEPOT) > 10.0 then return end
    drops = tonumber(drops)
    local pay = 500 * drops
    if drops > 5 then pay = pay + math.ceil(pay / 100 * 12) end
    player.Functions.AddMoney('bank', pay, 'haul')
end)

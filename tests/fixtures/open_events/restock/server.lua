local QBCore = exports['qb-core']:GetCoreObject()
local SHOPS = { grove = { coords = vector3(-48.0, -1757.0, 29.4), items = { bread = 10 } } }
RegisterNetEvent('stock:deliver', function(shop)
    local src = source
    local player = QBCore.Functions.GetPlayer(src)
    if not player or not SHOPS[shop] then return end
    if #(GetEntityCoords(GetPlayerPed(src)) - SHOPS[shop].coords) > 10.0 then return end
    for item, amount in pairs(SHOPS[shop].items) do SHOPS[shop].items[item] = amount + 5 end
    player.Functions.AddMoney('cash', 500, 'stock')
end)

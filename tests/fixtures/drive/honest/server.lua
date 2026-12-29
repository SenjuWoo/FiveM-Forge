local QBCore = exports['qb-core']:GetCoreObject()
local DESK <const> = vector3(100.0, 200.0, 30.0)
local PRICES <const> = { water = 5, bread = 3 }

RegisterNetEvent('honest:buy', function(item)
    local src = source
    local price = type(item) == 'string' and PRICES[item]
    local player = QBCore.Functions.GetPlayer(src)
    if not price or not player or #(GetEntityCoords(GetPlayerPed(src)) - DESK) > 5.0 then return end
    if player.Functions.RemoveMoney('cash', price, 'honest') and not exports['qb-inventory']:AddItem(src, 'water_bottle', 1, false, false, 'honest') then
        player.Functions.AddMoney('cash', price, 'honest: no room')
    end
end)

QBCore.Functions.CreateCallback('honest:price', function(_, cb, item)
    cb(type(item) == 'string' and PRICES[item] or false)
end)

QBCore.Commands.Add('fine', 'fine somebody', { { name = 'id', help = '' }, { name = 'amount', help = '' } }, true, function(_, args)
    local player, amount = QBCore.Functions.GetPlayer(tonumber(args[1])), tonumber(args[2])
    if not player or not amount or amount ~= amount or amount < 1 or amount > 5000 then return end
    player.Functions.RemoveMoney('bank', math.floor(amount), 'fine')
end, 'admin')

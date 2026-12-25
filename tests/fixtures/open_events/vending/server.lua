local QBCore = exports['qb-core']:GetCoreObject()
local STOCK = { { name = 'cola', price = 4, amount = 50 } }
RegisterNetEvent('vending:open', function(data)
    local src = source
    local player = QBCore.Functions.GetPlayer(src)
    if not player then return end
    exports['qb-inventory']:CreateShop({ name = 'vending', label = 'Vending', coords = data.coords, slots = #STOCK, items = STOCK })
    exports['qb-inventory']:OpenShop(src, 'vending')
end)

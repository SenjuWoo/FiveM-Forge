local QBCore = exports['qb-core']:GetCoreObject()
local RECIPES = { lockpick = { metalscrap = 22, plastic = 32 } }
RegisterNetEvent('craft:make', function(name, amount)
    local src = source
    local player = QBCore.Functions.GetPlayer(src)
    local recipe = RECIPES[name]
    amount = math.tointeger(tonumber(amount) or 0)
    if not player or not recipe or not amount or amount < 1 or amount > 10 then return end
    for item, need in pairs(recipe) do
        if not exports['qb-inventory']:RemoveItem(src, item, need * amount, false, 'craft') then
            TriggerClientEvent('QBCore:Notify', src, 'Something is missing', 'error')
            return
        end
    end
    exports['qb-inventory']:AddItem(src, name, amount, false, false, 'craft')
end)

--@ TAKE-HALF bad server.lua
local RECIPES = { lockpick = { metalscrap = 22, plastic = 32 } }
RegisterNetEvent('case:craft', function(name)
    local src = source
    local recipe = RECIPES[name]
    if not recipe then return end
    for item, need in pairs(recipe) do
        if not exports.ox_inventory:RemoveItem(src, item, need) then return end --!
    end
    exports.ox_inventory:AddItem(src, 'lockpick', 1)
end)
--@ TAKE-HALF bad server.lua
local QBCore = exports['qb-core']:GetCoreObject()
local PARTS = { 'metalscrap', 'plastic' }
RegisterNetEvent('case:craft', function()
    local src = source
    local player = QBCore.Functions.GetPlayer(src)
    if not player then return end
    for _, item in ipairs(PARTS) do
        local ok = player.Functions.RemoveItem(item, 1) --!
        if not ok then
            TriggerClientEvent('QBCore:Notify', src, 'Something is missing', 'error')
            return
        end
    end
    player.Functions.AddItem('lockpick', 1)
end)
--@ TAKE-HALF bad server.lua
local PARTS = { metalscrap = 22, plastic = 32 }
local function purchase(src) print(src) end
RegisterNetEvent('case:purchase', function()
    local src = source
    purchase(src)
    for item, need in pairs(PARTS) do
        if not exports.ox_inventory:RemoveItem(src, item, need) then return end --!
    end
    exports.ox_inventory:AddItem(src, 'lockpick', 1)
end)
--@ TAKE-HALF good server.lua
local PARTS = { metalscrap = 22, plastic = 32 }
RegisterNetEvent('case:looksfirst', function()
    local src = source
    for item, need in pairs(PARTS) do
        if exports.ox_inventory:GetItemCount(src, item) < need then return end
    end
    for item, need in pairs(PARTS) do
        if not exports.ox_inventory:RemoveItem(src, item, need) then return end
    end
    exports.ox_inventory:AddItem(src, 'lockpick', 1)
end)
--@ TAKE-HALF good server.lua
local PARTS = { metalscrap = 22, plastic = 32 }
RegisterNetEvent('case:givesback', function()
    local src = source
    local taken = {}
    for item, need in pairs(PARTS) do
        if not exports.ox_inventory:RemoveItem(src, item, need) then
            for back, count in pairs(taken) do exports.ox_inventory:AddItem(src, back, count) end
            return
        end
        taken[item] = need
    end
    exports.ox_inventory:AddItem(src, 'lockpick', 1)
end)
--@ TAKE-HALF good server.lua
local PARTS = { metalscrap = 22, plastic = 32 }
local function hasAll(src)
    for item, need in pairs(PARTS) do
        if exports.ox_inventory:Search(src, 'count', item) < need then return false end
    end
    return true
end
RegisterNetEvent('case:asksfirst', function()
    local src = source
    if not hasAll(src) then return end
    for item, need in pairs(PARTS) do
        if not exports.ox_inventory:RemoveItem(src, item, need) then return end
    end
    exports.ox_inventory:AddItem(src, 'lockpick', 1)
end)
--@ TAKE-HALF good server.lua
local THROWN = { 'grenade', 'ball' }
RegisterNetEvent('case:onlyone', function(weapon)
    local src = source
    for _, name in ipairs(THROWN) do
        if name == weapon then
            if not exports.ox_inventory:RemoveItem(src, name, 1) then return end
            break
        end
    end
end)
--@ TAKE-HALF good server.lua
RegisterNetEvent('case:sameitem', function()
    local src = source
    for _ = 1, 5 do
        if not exports.ox_inventory:RemoveItem(src, 'ore', 1) then return end
        exports.ox_inventory:AddItem(src, 'ingot', 1)
    end
end)

--@ CLIENT-PLACE bad server.lua
local STOCK = { { name = 'cola', price = 4, amount = 50 } }
RegisterNetEvent('case:vending', function(data)
    local src = source
    exports['qb-inventory']:CreateShop({ name = 'vending', label = 'Vending', coords = data.coords, slots = #STOCK, items = STOCK }) --!
    exports['qb-inventory']:OpenShop(src, 'vending')
end)
--@ CLIENT-PLACE bad server.lua
RegisterNetEvent('case:stash', function(coords)
    exports.ox_inventory:RegisterStash('locker', 'Locker', 20, 50000, nil, nil, coords) --!
end)
--@ CLIENT-PLACE bad server.lua
local shops = {}
function CreateShop(data) shops[data.name] = { coords = data.coords } end
RegisterNetEvent('case:own', function(data)
    CreateShop({ name = 'vending', coords = data.coords }) --!
end)
--@ CLIENT-PLACE good server.lua
local MACHINES = { pier = vector3(1.0, 2.0, 3.0) }
local STOCK = { { name = 'cola', price = 4, amount = 50 } }
RegisterNetEvent('case:vending', function(id)
    local src = source
    local coords = MACHINES[id]
    if not coords or #(GetEntityCoords(GetPlayerPed(src)) - coords) > 3.0 then return end
    exports['qb-inventory']:CreateShop({ name = 'vending', label = 'Vending', coords = coords, slots = #STOCK, items = STOCK })
    exports['qb-inventory']:OpenShop(src, 'vending')
end)
--@ CLIENT-PLACE good server.lua
RegisterNetEvent('case:drop', function()
    local coords = GetEntityCoords(GetPlayerPed(source))
    exports.ox_inventory:RegisterStash('bag', 'Bag', 20, 50000, nil, nil, coords)
end)

-- Cases for lint/economy.py, read by tests/test_lint.py. The form is explained in scripts.lua.

--@ SHOP-ANYWHERE bad server.lua
exports.ox_inventory:RegisterShop('Kiosk', { --!
    name = 'Kiosk',
    inventory = { { name = 'water', price = 5 } },
})
--@ SHOP-ANYWHERE bad server.lua
local wares = { { name = 'water', price = 5, amount = 50 } }
exports['qb-inventory']:CreateShop({ name = 'kiosk', label = 'Kiosk', items = wares }) --!
--@ SHOP-ANYWHERE bad server.lua
exports['qb-inventory']:CreateShop({ --!
    kiosk = { name = 'kiosk', label = 'Kiosk', items = { { name = 'water', price = 5, amount = 50 } } },
    bar = { name = 'bar', label = 'Bar', coords = vec3(1.0, 2.0, 3.0), items = { { name = 'beer', price = 9, amount = 50 } } },
})
--@ SHOP-ANYWHERE good server.lua
exports.ox_inventory:RegisterShop('Kiosk', {
    name = 'Kiosk',
    inventory = { { name = 'water', price = 5 } },
    locations = { vec3(1.0, 2.0, 3.0) },
})
exports.ox_inventory:RegisterShop('Bar', { name = 'Bar', inventory = { { name = 'beer', price = 9 } }, targets = { { loc = vec3(1.0, 2.0, 3.0) } } })
exports['qb-inventory']:CreateShop({ name = 'kiosk', label = 'Kiosk', coords = vec3(1.0, 2.0, 3.0), items = { { name = 'water', price = 5, amount = 50 } } })
for name, shop in pairs(Config.Shops) do
    exports.ox_inventory:RegisterShop(name, shop)
    exports.ox_inventory:RegisterShop(name, { name = shop.label, inventory = shop.items, locations = shop.places })
end
--@ + config.lua
Config = { Shops = {} }
--@ + manifest
shared_script 'config.lua'

--@ SHOP-NO-PRICE bad server.lua
exports.ox_inventory:RegisterShop('Kiosk', {
    name = 'Kiosk',
    inventory = {
        { name = 'water', price = 5 },
        { name = 'bread' }, --!
        { name = 'cola', currency = 'black_money' }, --!
    },
    locations = { vec3(1.0, 2.0, 3.0) },
})
--@ SHOP-NO-PRICE bad server.lua
local wares = {
    { name = 'water', amount = 50 }, --!
}
exports['qb-inventory']:CreateShop({ name = 'kiosk', label = 'Kiosk', coords = vec3(1.0, 2.0, 3.0), items = wares })
--@ SHOP-NO-PRICE bad data/shops.lua
return {
    General = {
        name = 'Shop',
        inventory = {
            { name = 'burger', price = 10 },
            { name = 'phone', metadata = { type = 'used' } }, --!
        },
        locations = { vec3(25.7, -1347.3, 29.49) },
    },
}
--@ SHOP-NO-PRICE good data/shops.lua
return {
    General = {
        name = 'Shop',
        inventory = { { name = 'burger', price = 10 }, { name = 'leaflet', price = 0 } },
        locations = { vec3(25.7, -1347.3, 29.49) },
    },
    Vending = { name = 'Machine', inventory = { { name = 'cola', price = 2 } }, model = { `prop_vend_soda_02` } },
}
--@ + server.lua
local wares = { { name = 'water', amount = 50 } }
print(#wares)

--@ CRAFT-ZERO bad data/crafting.lua
return {
    {
        name = 'bench',
        items = {
            { name = 'lockpick', ingredients = { scrapmetal = 5, hammer = 0 }, duration = 5000 }, --!
        },
        points = { vec3(1.0, 2.0, 3.0) },
    },
}
--@ CRAFT-ZERO good data/crafting.lua
return {
    {
        name = 'bench',
        items = {
            { name = 'lockpick', ingredients = { scrapmetal = 5, WEAPON_HAMMER = 0.05 }, duration = 0 },
        },
        points = { vec3(1.0, 2.0, 3.0) },
    },
}
--@ + server.lua
local recipes = { lockpick = { ingredients = { scrapmetal = 5, hammer = 0 } } } -- a script of its own may give 0 a meaning
print(#recipes)

--@ HOOK-ERROR bad server.lua
exports.ox_inventory:registerHook('swapItems', function(payload)
    if payload.toSlot.name == 'evidence_bag' then return false end --!
    return true
end)
--@ HOOK-ERROR bad server.lua
local ESX = exports.es_extended:getSharedObject()
exports.ox_inventory:registerHook('buyItem', function(payload)
    return ESX.GetPlayerFromId(payload.source).job.name == 'police' --!
end, { itemFilter = { WEAPON_PISTOL = true } })
--@ + manifest
dependency 'es_extended'
--@ HOOK-ERROR bad server.lua
local function mayBuy(shopType, purchase)
    local player = exports['qb-core']:GetPlayer(purchase.source)
    return shopType ~= 'armory' or player.PlayerData.job.name == 'police' --!
end
exports['qb-inventory']:AddHook('ItemBought', mayBuy)
--@ + manifest
dependency 'qb-core'
--@ HOOK-ERROR good server.lua
local ESX = exports.es_extended:getSharedObject()
exports.ox_inventory:registerHook('swapItems', function(payload)
    local target = payload.toSlot
    if type(target) == 'table' and target.name == 'evidence_bag' then return false end
    if payload.fromSlot.name == 'evidence_bag' then return false end
    local ok, allowed = pcall(function() return payload.toSlot.name ~= 'badge' and ESX.GetPlayerFromId(payload.source).job.name == 'police' end)
    return ok and allowed
end)
exports.ox_inventory:registerHook('buyItem', function(payload)
    local player = ESX.GetPlayerFromId(payload.source)
    if not player then return false end
    return player.job.name == 'police'
end)
--@ + manifest
dependency 'es_extended'

--@ HOOK-WAIT bad server.lua
exports.ox_inventory:registerHook('buyItem', function(payload) --!
    return MySQL.scalar.await('SELECT 1 FROM licences WHERE player = ?', { payload.source }) ~= nil
end)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'
--@ HOOK-WAIT good server.lua
local licences = {}
exports.ox_inventory:registerHook('buyItem', function(payload)
    MySQL.insert('INSERT INTO purchases (item) VALUES (?)', { payload.itemName })
    SetTimeout(1000, function() Wait(100) print(payload.itemName) end)
    return licences[payload.source] == true
end)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'

--@ STASH-OPEN bad server.lua
RegisterNetEvent('case:open', function(id)
    exports['qb-inventory']:OpenInventory(source, id, { slots = 10, maxweight = 10000 }) --!
end)
RegisterNetEvent('case:close', function(id)
    local src = source
    if #(GetEntityCoords(GetPlayerPed(src)) - vec3(1.0, 2.0, 3.0)) > 3.0 then return end
    exports.ox_inventory:forceOpenInventory(src, 'stash', id) --!
end)
RegisterNetEvent('case:evidence', function()
    exports['qb-inventory']:OpenInventory(source, 'evidence', { slots = 10, maxweight = 10000 }) --!
end)
--@ STASH-OPEN good server.lua
local Stashes = { locker = { coords = vec3(1.0, 2.0, 3.0), slots = 10 } }
RegisterNetEvent('case:open', function(id)
    local src, stash = source, Stashes[id]
    if not stash or #(GetEntityCoords(GetPlayerPed(src)) - stash.coords) > 3.0 then return end
    exports['qb-inventory']:OpenInventory(src, id, { slots = stash.slots, maxweight = 10000 })
end)
RegisterNetEvent('case:own', function()
    local src = source
    local player = exports['qb-core']:GetPlayer(src)
    if not player then return end
    local id = ('locker_%s'):format(player.PlayerData.citizenid)
    exports['qb-inventory']:OpenInventory(src, id, { slots = 10, maxweight = 10000 })
end)
RegisterNetEvent('case:bag', function() exports['qb-inventory']:OpenInventory(source) end)
AddEventHandler('case:internal', function(src, id) exports['qb-inventory']:OpenInventory(src, id) end)
--@ + manifest
dependencies { 'qb-core', 'qb-inventory' }

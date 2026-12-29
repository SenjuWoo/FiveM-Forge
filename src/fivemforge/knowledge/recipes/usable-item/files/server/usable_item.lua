-- What happens when a player uses {{item}}. The item is gone before the effect: whoever fails halfway loses it, nobody gets it twice.
local ITEM <const> = '{{item}}'
local PAUSE <const> = 10 -- seconds until the same player can use another one

local usedAt = {} ---@type table<integer, integer>

---The effect. It runs on the server; use TriggerClientEvent for what only a client can show, like an animation.
---@param src integer
local function use(src)
    SetPedArmour(GetPlayerPed(src), 100)
end

---@param src integer
---@return boolean
local function mayUse(src)
    local ped = GetPlayerPed(src)
    if ped == 0 or GetEntityHealth(ped) == 0 then return false end
    return not usedAt[src] or GetGameTimer() - usedAt[src] >= PAUSE * 1000
end
--@if framework=ox

-- ox_inventory/data/items.lua: ['{{item}}'] = { label = '...', weight = 500, server = { export = '{{name}}.use' } },
-- Add client = { usetime = 2500, cancel = true } there for a progress bar.
exports('use', function(event, _, inventory)
    if event == 'usingItem' then return mayUse(inventory.id) end -- false stops it, and the item stays
    if event == 'usedItem' then -- one item is already gone
        usedAt[inventory.id] = GetGameTimer()
        use(inventory.id)
    end
end)
--@else

---@param src integer
---@param take fun(): boolean
local function tryToUse(src, take)
    if not mayUse(src) then return end
    usedAt[src] = GetGameTimer()
    if take() then use(src) end
end
--@end
--@if framework=auto,own,standalone

-- On ox_core and a core of your own the item needs this in ox_inventory/data/items.lua: server = { export = '{{name}}.use' }
Framework.onUse(ITEM, function(src)
    tryToUse(src, function() return Framework.removeItem(src, ITEM, 1) end)
end)
--@else if framework=esx

local ESX = exports.es_extended:getSharedObject()
ESX.RegisterUsableItem(ITEM, function(src)
    local player = ESX.GetPlayerFromId(src)
    if not player then return end
    tryToUse(src, function()
        if player.getInventoryItem(ITEM).count < 1 then return false end
        player.removeInventoryItem(ITEM, 1)
        return true
    end)
end)
--@else if framework=qbcore

exports['qb-core']:CreateUseableItem(ITEM, function(src, item)
    tryToUse(src, function() return exports['qb-inventory']:RemoveItem(src, ITEM, 1, item.slot, 'used') == true end)
end)
--@else if framework=qbox

exports.qbx_core:CreateUseableItem(ITEM, function(src, item)
    tryToUse(src, function() return (exports.ox_inventory:RemoveItem(src, ITEM, 1, nil, item.slot)) == true end)
end)
--@end

AddEventHandler('playerDropped', function() usedAt[source] = nil end)

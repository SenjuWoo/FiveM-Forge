-- What the inventory does not check itself: it measures the distance when a shop opens, but not when something is bought.
local REACH <const> = 10.0 -- metres a customer may walk with the shop open
--@if framework=qbcore
local INVENTORY <const> = 'qb-inventory'
--@else
local INVENTORY <const> = 'ox_inventory'
local TOOLS <const> = {} ---@type table<string, string> what is made = the item that has to be there and is not used up, like { lockpick = 'hammer' }
--@end

--@if framework=qbcore
local opened = {} ---@type table<integer, { shop: string, coords: vector3, info: table? }>
--@else
local opened = {} ---@type table<integer, { shop: string, coords: vector3 }>
--@end
--@if framework!=qbcore
local busyUntil = {} ---@type table<integer, integer>
--@end

---The inventory takes a hook that fails for a yes. Here it is a no.
---@param check fun(...): boolean
local function strict(check)
    return function(...)
        local ok, answer = pcall(check, ...)
        if not ok then print(('^1%s: %s^7'):format(INVENTORY, answer)) end
        return ok and answer
    end
end

---@param src integer
---@param shop string
local function open(src, shop)
    opened[src] = { shop = shop, coords = GetEntityCoords(GetPlayerPed(src)) }
    return true
end

---@param src integer
---@param shop string
local function atShop(src, shop)
    local at = opened[src]
    return at ~= nil and at.shop == shop and #(GetEntityCoords(GetPlayerPed(src)) - at.coords) <= REACH
end
--@if framework=qbcore

local function register()
    exports['qb-inventory']:AddHook('ShopOpened', strict(function(_, data)
        return open(data.source, data.shop.name)
    end))
    exports['qb-inventory']:AddHook('ItemBought', strict(function(_, data)
        if data.amount < 1 or data.amount % 1 ~= 0 or not atShop(data.toId, data.shop.name) then return false end -- it would sell a tenth of an item
        opened[data.toId].info = data.item.info
        return true
    end))
    -- What is written on a bought item comes from the client. The money is gone by now, so this one replaces and never refuses.
    exports['qb-inventory']:AddHook('ItemAdded', function(kind, data)
        local info = data.reason == 'shop-purchase' and next(data.item.info) and opened[data.toId] and opened[data.toId].info
        if not info then return end
        if kind == 'weapon' then info.quality, info.serie = info.quality or 100, info.serie or ('%08X'):format(math.random(0, 0xFFFFFFFF)) end
        return info
    end)
end
--@else

---Which of a shop's places it is. A shop without places has its own name there, or nothing.
local function shopOf(payload)
    return ('%s %s'):format(payload.shopType, tonumber(payload.shopId) or '')
end

local function register()
    exports.ox_inventory:registerHook('openShop', strict(function(payload)
        return open(payload.source, shopOf(payload))
    end))
    exports.ox_inventory:registerHook('buyItem', strict(function(payload)
        return atShop(payload.source, shopOf(payload))
    end))
    exports.ox_inventory:registerHook('craftItem', strict(function(payload)
        local src, recipe, now = payload.source, payload.recipe, GetGameTimer()
        local tool = TOOLS[recipe.name]
        if tool and exports.ox_inventory:GetItemCount(src, tool) < 1 then return false end
        if now < (busyUntil[src] or 0) then return false end -- the inventory leaves the waiting to the client
        busyUntil[src] = now + (recipe.duration or 3000)
        return true
    end))
end
--@end

if GetResourceState(INVENTORY) == 'started' then register() end
AddEventHandler('onServerResourceStart', function(resource)
    if resource == INVENTORY then register() end -- a restart of the inventory forgets the hooks
end)

AddEventHandler('playerDropped', function()
    opened[source] = nil
--@if framework!=qbcore
    busyUntil[source] = nil
--@end
end)

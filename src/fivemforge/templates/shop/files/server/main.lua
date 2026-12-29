local stock = {} ---@type table<string, table<string, integer>> pieces left of the items with a limited stock

local function restock()
    for shopId, shop in pairs(Config.Shops) do
        stock[shopId] = {}
        for _, item in ipairs(shop.sells or {}) do stock[shopId][item.name] = item.stock end
    end
end

---The shop when the player stands in it and may use it.
---@param src integer
---@param shopId any what the client sent
---@return Shop?
local function shopAt(src, shopId)
    local shop = type(shopId) == 'string' and Config.Shops[shopId]
    if not shop or not Framework.charId(src) then return nil end

    if shop.jobs then
        local job = Framework.job(src)
        local grade = job and job.duty and shop.jobs[job.name]
        if not grade or job.grade < grade then return nil end
    end
    for _, location in ipairs(shop.locations) do
        if Guard.near(src, location.xyz, Config.Distance + 3.0) then return shop end
    end
end

---@param list ShopItem[]?
---@param name any
---@return ShopItem?
local function find(list, name)
    for _, item in ipairs(list or {}) do
        if item.name == name then return item end
    end
end

---@param src integer
---@param shopId any
---@return table<string, integer>? stock nil when the player cannot use this shop
lib.callback.register('{{name}}:open', function(src, shopId)
    if not Guard.allow(src, 'open', 2, 4) then return nil end
    return shopAt(src, shopId) and stock[shopId]
end)

---@return boolean done
---@return string message a key in locales/
lib.callback.register('{{name}}:buy', function(src, shopId, itemName, count, account)
    if not Guard.allow(src, 'trade', 2, 4) then return false, 'slow_down' end

    local shop = shopAt(src, shopId)
    local item = shop and find(shop.sells, itemName)
    count = Guard.int(count, 1, Config.MaxPerPurchase)
    if not item or not count or (account ~= 'cash' and account ~= 'bank') then return false, 'refused' end

    local left = stock[shopId]
    if item.stock and left[item.name] < count then return false, 'sold_out' end
    if not Framework.canCarry(src, item.name, count) then return false, 'no_room' end

    -- Reserved before anything can wait, so two customers never get the same piece.
    if item.stock then left[item.name] = left[item.name] - count end

    local price = item.price * count
    local paid = price == 0 or Framework.removeMoney(src, account, price, '{{name}}')
    if paid and Framework.addItem(src, item.name, count) then
        TriggerEvent('{{name}}:bought', src, shopId, item.name, count, price)
        return true, 'bought'
    end

    if item.stock then left[item.name] = left[item.name] + count end
    if paid and price > 0 then Framework.addMoney(src, account, price, '{{name}} refund') end
    return false, paid and 'no_room' or 'no_money'
end)

---@return boolean done
---@return string message a key in locales/
lib.callback.register('{{name}}:sell', function(src, shopId, itemName, count)
    if not Guard.allow(src, 'trade', 2, 4) then return false, 'slow_down' end

    local shop = shopAt(src, shopId)
    local item = shop and find(shop.buys, itemName)
    count = Guard.int(count, 1, Config.MaxPerPurchase)
    if not item or not count then return false, 'refused' end
    if not Framework.removeItem(src, item.name, count) then return false, 'no_item' end

    Framework.addMoney(src, 'cash', item.price * count, '{{name}}')
    TriggerEvent('{{name}}:sold', src, shopId, item.name, count, item.price * count)
    return true, 'sold'
end)

-- Not a cron line: `*/45` there means at minute 0 and 45, and everything above 59 once an hour.
CreateThread(function()
    while true do
        restock()
        Wait(Config.RestockMinutes * 60000)
    end
end)

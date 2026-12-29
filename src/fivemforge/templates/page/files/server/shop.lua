-- The server decides everything: a client only says what it would like to buy, and where it stands.
local prices, labels = {}, {} ---@type table<string, integer>, table<string, string>
for _, good in ipairs(Config.Goods) do
    prices[good.item], labels[good.item] = good.price, good.label
end

---@param src integer
---@param shopId any what the client sent
---@return string? charId nil when this player cannot use this counter right now
local function checkedBuyer(src, shopId)
    local shop = type(shopId) == 'string' and Config.Shops[shopId]
    if not shop or not Guard.near(src, shop.coords, Config.Distance + 1.5) then return nil end
    return Framework.charId(src)
end

---@param lines any
---@return { item: string, count: integer }[]? basket nil when anything in it is not for sale
---@return integer total
local function checkedBasket(lines)
    if type(lines) ~= 'table' or #lines == 0 or #lines > #Config.Goods then return nil, 0 end

    local basket, seen, total = {}, {}, 0
    for i = 1, #lines do
        local line = type(lines[i]) == 'table' and lines[i] or {}
        local item = line.item
        local count = Guard.int(line.count, 1, Config.MaxPerItem)
        if type(item) ~= 'string' or not prices[item] or seen[item] or not count then return nil, 0 end

        seen[item] = true
        basket[i] = { item = item, count = count }
        total = total + prices[item] * count
    end
    return basket, total
end

---@param src integer
---@return { cash: integer, bank: integer }
local function balanceOf(src)
    return { cash = Framework.getMoney(src, 'cash'), bank = Framework.getMoney(src, 'bank') }
end

---@param src integer
---@param account 'cash'|'bank'
---@param basket { item: string, count: integer }[]
---@param total integer
---@return boolean ok
---@return string text a key in locales/
---@return integer paid
local function purchase(src, account, basket, total)
    for _, line in ipairs(basket) do
        if not Framework.canCarry(src, line.item, line.count) then return false, 'no_room', 0 end
    end
    if not Framework.removeMoney(src, account, total, '{{name}}') then return false, 'no_money', 0 end

    local refund = 0 -- each item may fit alone and still not all together
    for _, line in ipairs(basket) do
        if not Framework.addItem(src, line.item, line.count) then refund = refund + prices[line.item] * line.count end
    end
    if refund > 0 then Framework.addMoney(src, account, refund, '{{name}}') end
    if refund == total then return false, 'no_room', 0 end
    return true, refund > 0 and 'bought_part' or 'bought', total - refund
end

RegisterNetEvent('{{name}}:open', function(shopId)
    local src = source
    if not Guard.allow(src, 'open', 1, 3) or not checkedBuyer(src, shopId) then return end
    TriggerClientEvent('{{name}}:open', src, shopId, balanceOf(src))
end)

RegisterNetEvent('{{name}}:buy', function(shopId, account, lines)
    local src = source
    if not Guard.allow(src, 'buy', 1, 3) then
        return TriggerClientEvent('{{name}}:result', src, { ok = false, text = 'slow_down' })
    end

    local charId = checkedBuyer(src, shopId)
    local basket, total = checkedBasket(lines)
    if not charId or not basket or (account ~= 'cash' and account ~= 'bank') then
        return TriggerClientEvent('{{name}}:result', src, { ok = false, text = 'refused' })
    end

    local ran, ok, text, paid = Guard.exclusive('buy:' .. charId, function() return purchase(src, account, basket, total) end)
    if not ran then return TriggerClientEvent('{{name}}:result', src, { ok = false, text = 'refused' }) end

    TriggerClientEvent('{{name}}:result', src, { ok = ok, text = text, total = paid, balance = balanceOf(src) })
    if ok then TriggerEvent('{{name}}:bought', src, basket, paid, account) end
end)

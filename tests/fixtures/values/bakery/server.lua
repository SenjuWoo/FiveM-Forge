local shelf = { { name = 'bun', price = 4, stock = 20 }, { name = 'cake', price = 9, stock = 3 } }

RegisterNetEvent('bakery:buy', function(slot, count)
    local src, item = source, shelf[slot]
    count = math.floor(tonumber(count) or 0)
    if not item or count < 1 or count > item.stock then return end
    if not exports.purse:RemoveMoney(src, item.price * count) then return end
    exports.ox_inventory:AddItem(src, item.name, count)
end)

RegisterNetEvent('bakery:order', function(cart)
    local src, total = source, 0
    if type(cart) ~= 'table' or #cart > 10 then return end
    for _, line in ipairs(cart) do
        local item, count = shelf[line.slot], math.tointeger(line.count)
        if not item or not count or count < 1 or count > item.stock then return end
        total = total + item.price * count
    end
    if not exports.purse:RemoveMoney(src, total) then return end
    for _, line in ipairs(cart) do
        local item = shelf[line.slot]
        exports.ox_inventory:AddItem(src, item.name, line.count)
        item.stock = item.stock - line.count
    end
end)

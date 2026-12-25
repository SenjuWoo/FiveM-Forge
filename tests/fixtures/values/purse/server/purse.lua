local purses = {} -- [player id] = money

local function change(src, amount, op)
    amount = tonumber(amount)
    if not amount or amount < 0 then return false end
    local old = purses[src] and purses[src].money or 0
    if op == 'remove' and old < amount then return false end
    purses[src] = purses[src] or {}
    if op == 'add' then purses[src].money = old + amount else purses[src].money = old - amount end
    return true
end

exports('AddMoney', function(src, amount) return change(src, amount, 'add') end)
exports('RemoveMoney', function(src, amount) return change(src, amount, 'remove') end)
exports('Money', function(src) return purses[src] and purses[src].money or 0 end)

AddEventHandler('playerDropped', function() purses[source] = nil end)

local Kit = exports.kit:GetKit()
local PRICES = { bread = 5, cake = 12 }

local function staff(name, fn)
    Kit.OnRequest('shop:' .. name, function(src, ...)
        if Kit.HasRight(src, 'shop.staff') then return fn(src, ...) end
    end)
end

Kit.OnRequest('shop:sell', function(src, item, count)
    if not PRICES[item] then return end
    exports.ox_inventory:AddItem(src, item, count)
end)

staff('refund', function(src, amount)
    exports.ox_inventory:AddItem(src, 'money', amount)
end)

local API = {}

API.cancel = function(src, id)
    MySQL.update('DELETE FROM orders WHERE id = ?', { id })
end

function API.pay(src, id)
    exports.ox_inventory:AddItem(src, 'money', id)
end

Kit.OnRequest('shop:api', function(src, name, ...)
    return API[name] and API[name](src, ...)
end)

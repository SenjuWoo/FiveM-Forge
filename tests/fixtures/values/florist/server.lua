RegisterNetEvent('florist:tip', function(amount)
    amount = tonumber(amount) or 0
    if amount <= 0 or amount > 500 then return end
    exports.purse:RemoveMoney(source, amount)
end)

RegisterNetEvent('florist:rent', function(days)
    if math.type(days) ~= 'integer' or days < 1 or days > 30 then return end
    if exports.purse:RemoveMoney(source, days * 20) then TriggerClientEvent('florist:rented', source, days) end
end)

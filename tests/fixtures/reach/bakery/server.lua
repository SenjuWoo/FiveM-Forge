Kit.OnRequest('bakery:buy', function(src, count)
    exports.ox_inventory:AddItem(src, 'bread', count)
end)

Kit.Command('givecash', 'Give money', 'admin', function(src, args)
    exports.ox_inventory:AddItem(tonumber(args[1]), 'money', tonumber(args[2]))
end)

for item, food in pairs({ bread = 20, cake = 35 }) do
    Kit.UsableItem(item, function(src, used)
        TriggerClientEvent('bakery:eat', src, food, used.metadata)
    end)
end

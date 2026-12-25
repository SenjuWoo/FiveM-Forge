RegisterNetEvent('tavern:order', function(drink)
    print(source, drink)
end)

if not Bridge.IsOther() then return end

RegisterCommand('oldmenu', function(src, args)
    exports.ox_inventory:AddItem(src, args[1], 1)
end, false)

function Kit.Command(name, help, right, fn)
    RegisterCommand(name, function(src, args)
        if right and not Kit.HasRight(src, right) then return end
        fn(src, args)
    end, false)
end

Kit.Command('me', 'Say what you do', nil, function(src, args)
    TriggerClientEvent('kit:me', -1, src, table.concat(args, ' '))
end)

local bags = {}

function Kit.ItemInSlot(src, slot)
    return bags[src] and bags[src][slot]
end

function Kit.GetPlayer(src)
    return Kit.Players[src]
end

exports('GetKit', function()
    return Kit
end)

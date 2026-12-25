Bridge = {}

function Bridge.IsOther()
    return GetResourceState('other_core') == 'started'
end

if IsDuplicityVersion() then
    Bridge.players = {}
    return
end

RegisterNetEvent('tavern:round', function(count)
    print(count)
end)

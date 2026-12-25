-- Cancelled here, a hit never reaches the client of the victim.
AddEventHandler('weaponDamageEvent', function(attacker, data)
    local ped = GetPlayerPed(attacker)
    if ped ~= 0 and SafeZones.at(GetEntityCoords(ped)) then return CancelEvent() end

    for _, netId in ipairs(data.hitGlobalIds or { data.hitGlobalId }) do
        local victim = NetworkGetEntityFromNetworkId(netId)
        if victim ~= 0 and DoesEntityExist(victim) and SafeZones.at(GetEntityCoords(victim)) then return CancelEvent() end
    end
end)

AddEventHandler('explosionEvent', function(_, data)
    if SafeZones.at(vector3(data.posX, data.posY, data.posZ)) then CancelEvent() end
end)

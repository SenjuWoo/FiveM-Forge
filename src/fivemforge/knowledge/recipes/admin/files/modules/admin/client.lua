RegisterNetEvent('{{name}}:adminHeal', function()
    local ped = PlayerPedId()
    if IsEntityDead(ped) then
        local at = GetEntityCoords(ped)
        NetworkResurrectLocalPlayer(at.x, at.y, at.z, GetEntityHeading(ped), true, false)
        ped = PlayerPedId()
    end
    ClearPedBloodDamage(ped)
    SetEntityHealth(ped, GetEntityMaxHealth(ped))
end)

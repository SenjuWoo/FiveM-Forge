local UNARMED <const> = joaat('WEAPON_UNARMED')

---@param text string
local function tell(text)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandThefeedPostTicker(false, true)
end

CreateThread(function()
    local inside
    while true do
        local ped = PlayerPedId()
        local zone = SafeZones.at(GetEntityCoords(ped))
        if zone ~= inside then
            tell(zone and ('%s: this is a safe zone.'):format(zone.name) or 'You left the safe zone.')
            if zone then SetCurrentPedWeapon(ped, UNARMED, true) end
            inside = zone
        end
        if inside then DisablePlayerFiring(PlayerId(), true) end
        Wait(inside and 0 or 500)
    end
end)

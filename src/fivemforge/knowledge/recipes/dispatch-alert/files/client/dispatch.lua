local BLIP_SECONDS <const> = 90
local COMMAND <const> = '{{ident}}_dispatch'
local latest ---@type vector3?
local blips = {}

RegisterNetEvent('{{name}}:dispatch', function(title, code, coords, urgent)
    latest = coords
    local street = GetStreetNameFromHashKey((GetStreetNameAtCoord(coords.x, coords.y, coords.z)))

    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(('%s~n~%s'):format(title, street))
    EndTextCommandThefeedPostMessagetext('CHAR_CALL911', 'CHAR_CALL911', false, 1, 'Dispatch', code)
    PlaySoundFrontend(-1, urgent and 'TIMER_STOP' or 'SELECT', 'HUD_MINI_GAME_SOUNDSET', true)

    local blip = AddBlipForCoord(coords.x, coords.y, coords.z)
    blips[blip] = true
    SetBlipSprite(blip, 161)
    SetBlipColour(blip, 1)
    SetBlipFlashes(blip, urgent)
    BeginTextCommandSetBlipName('STRING')
    AddTextComponentSubstringPlayerName(('%s %s'):format(code, title))
    EndTextCommandSetBlipName(blip)
    SetTimeout(BLIP_SECONDS * 1000, function()
        if blips[blip] then RemoveBlip(blip) end
        blips[blip] = nil
    end)
end)

RegisterCommand('+' .. COMMAND, function()
    if latest and not IsPauseMenuActive() and not IsNuiFocused() then SetNewWaypoint(latest.x, latest.y) end
end, false)
RegisterCommand('-' .. COMMAND, function() end, false)
RegisterKeyMapping('+' .. COMMAND, 'Route to the latest police alert', 'keyboard', 'G')

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for blip in pairs(blips) do RemoveBlip(blip) end
end)

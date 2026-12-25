local KEY = '+{{ident}}'
local current ---@type string? the point the player stands at
--@if example=full
local searching = false
local blips = {}
--@end

---@param message string
local function notify(message)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(message)
    EndTextCommandThefeedPostTicker(false, true)
end

--@if example=full
---Plays the search animation until the time is over or the player walks off.
---@param seconds integer
local function search(seconds)
    searching = true
    local point = current
    TaskStartScenarioInPlace(PlayerPedId(), Config.SearchScenario, 0, true)

    local doneAt = GetGameTimer() + seconds * 1000
    while searching and current == point and GetGameTimer() < doneAt do Wait(100) end

    ClearPedTasks(PlayerPedId())
    TriggerServerEvent(searching and current == point and '{{name}}:finish' or '{{name}}:cancel')
    searching = false
end

--@end
RegisterCommand(KEY, function()
    if not current or IsPauseMenuActive() then return end
--@if example=full
    if searching then
        searching = false -- the same key stops the search
    else
        TriggerServerEvent('{{name}}:start', current)
    end
--@else
    TriggerServerEvent('{{name}}:use', current)
--@end
end, false)
RegisterCommand('-{{ident}}', function() end, false)
RegisterKeyMapping(KEY, locale('key_name'), 'keyboard', Config.Key)

RegisterNetEvent('{{name}}:result', function(result, value)
--@if example=full
    if result == 'search' then return search(value) end
--@end
    notify(locale(result, value))
end)

CreateThread(function()
    local keyHint = ('~INPUT_%08X~'):format(joaat(KEY) & 0xFFFFFFFF)
    AddTextEntry('{{ident}}_help', locale('help', keyHint))
--@if example=full
    AddTextEntry('{{ident}}_stop', locale('help_stop', keyHint))

    for id, point in pairs(Config.Points) do
        local blip = AddBlipForCoord(point.coords.x, point.coords.y, point.coords.z)
        SetBlipSprite(blip, Config.Blip.sprite)
        SetBlipColour(blip, Config.Blip.colour)
        SetBlipScale(blip, Config.Blip.scale)
        SetBlipAsShortRange(blip, true)
        BeginTextCommandSetBlipName('STRING')
        AddTextComponentSubstringPlayerName(point.label)
        EndTextCommandSetBlipName(blip)
        blips[id] = blip
    end
--@end

    local r, g, b, a = table.unpack(Config.MarkerColour)
    while true do
        local position = GetEntityCoords(PlayerPedId())
        local inside, wait = nil, 500

        for id, point in pairs(Config.Points) do
            local distance = #(position - point.coords)
            if distance < Config.MarkerDistance then
                wait = 0 -- markers and help texts last one frame
                DrawMarker(1, point.coords.x, point.coords.y, point.coords.z - 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                    1.5, 1.5, 0.6, r, g, b, a, false, false, 2, false, nil, nil, false)
                if distance < Config.Distance then
                    inside = id
--@if example=full
                    DisplayHelpTextThisFrame(searching and '{{ident}}_stop' or '{{ident}}_help', false)
--@else
                    DisplayHelpTextThisFrame('{{ident}}_help', false)
--@end
                end
            end
        end

        current = inside
        Wait(wait)
    end
end)
--@if example=full

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end

    if searching then ClearPedTasks(PlayerPedId()) end
    for _, blip in pairs(blips) do RemoveBlip(blip) end
end)
--@end

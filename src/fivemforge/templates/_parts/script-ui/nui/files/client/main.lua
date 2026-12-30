local KEY = '+{{ident}}'
local current ---@type string? the point the player stands at
local open = false
--@if example=full
local searching = false
local blips = {}
--@end

---@param action string
---@param data table?
local function send(action, data)
    SendNUIMessage({ action = action, data = data })
end

---@param visible boolean
local function setOpen(visible)
    open = visible
    SetNuiFocus(visible, visible)
    if visible then
        send('open', { title = Config.Points[current].label })
    else
        send('close')
    end
end

--@if example=full
---@param seconds integer
local function search(seconds)
    searching = true
    send('search', { seconds = seconds })
    TaskStartScenarioInPlace(PlayerPedId(), Config.SearchScenario, 0, true)

    local doneAt = GetGameTimer() + seconds * 1000
    while open and searching and GetGameTimer() < doneAt do Wait(100) end

    ClearPedTasks(PlayerPedId())
    TriggerServerEvent(open and searching and '{{name}}:finish' or '{{name}}:cancel')
    searching = false
end

--@end
RegisterCommand(KEY, function()
    if current and not open and not IsPauseMenuActive() then setOpen(true) end
end, false)
RegisterCommand('-{{ident}}', function() end, false)
RegisterKeyMapping(KEY, locale('key_name'), 'keyboard', Config.Key)

-- The page asks for its texts when it has loaded; messages sent before that are lost.
RegisterNUICallback('ready', function(_, cb)
--@if example=full
    cb({ use = locale('page_use'), close = locale('page_close'), intro = locale('page_intro'), searching = locale('searching') })
--@else
    cb({ use = locale('page_use'), close = locale('page_close'), intro = locale('page_intro') })
--@end
end)

RegisterNUICallback('use', function(_, cb)
    cb(true)
--@if example=full
    if open and current and not searching then TriggerServerEvent('{{name}}:start', current) end
--@else
    if open and current then TriggerServerEvent('{{name}}:use', current) end
--@end
end)

RegisterNUICallback('close', function(_, cb)
    cb(true)
    if open then setOpen(false) end
end)

RegisterNetEvent('{{name}}:result', function(result, value)
--@if example=full
    if result == 'search' then return search(value) end
--@end
    send('result', { text = locale(result, value), good = result == 'claimed' })
end)

CreateThread(function()
    AddTextEntry('{{ident}}_help', locale('help', ('~INPUT_%08X~'):format(joaat(KEY) & 0xFFFFFFFF)))
--@if example=full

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
                    if not open then DisplayHelpTextThisFrame('{{ident}}_help', false) end
                end
            end
        end

        current = inside
        if open and not current then setOpen(false) end -- pushed away, teleported or respawned
        Wait(wait)
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end

    if open then SetNuiFocus(false, false) end
--@if example=full
    if searching then ClearPedTasks(PlayerPedId()) end
    for _, blip in pairs(blips) do RemoveBlip(blip) end
--@end
end)

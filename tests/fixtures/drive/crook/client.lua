local QBCore = exports['qb-core']:GetCoreObject()
local DESK = vector3(100.0, 200.0, 30.0)
RegisterCommand('crook', function()
    SetNuiFocus(true, true)
    SendNUIMessage({ action = 'open' })
end, false)
RegisterNUICallback('order', function(data, cb)
    if not data.item then return end
    cb('ok')
end)
RegisterCommand('dance', function()
    CreateThread(function()
        while true do
            Wait(0)
            DrawMarker(1, DESK.x, DESK.y, DESK.z, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 255, 0, 0, 100, false, false, 2, false, nil, nil, false)
        end
    end)
end, false)
CreateThread(function()
    while true do
        local near = #(GetEntityCoords(PlayerPedId()) - DESK) < 2.0
        if near and IsControlJustPressed(0, 38) then
            local box = CreateObject(`prop_box`, DESK.x, DESK.y, DESK.z, true, true, false)
            FreezeEntityPosition(PlayerPedId(), true)
            print(box.model)
        end
        Wait(near and 0 or 500)
    end
end)

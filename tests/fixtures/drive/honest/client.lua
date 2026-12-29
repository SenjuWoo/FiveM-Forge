local DESK <const> = vector3(100.0, 200.0, 30.0)
local MODEL <const> = `prop_paper_bag_01`
local dancing, bag = false, nil

RegisterCommand('honest', function()
    SetNuiFocus(true, true)
    SendNUIMessage({ action = 'open' })
end, false)

RegisterNUICallback('close', function(_, cb)
    SetNuiFocus(false, false)
    cb({})
end)

RegisterNUICallback('order', function(data, cb)
    if type(data.item) ~= 'string' then return cb({}) end
    TriggerServerEvent('honest:buy', data.item)
    cb({})
end)

RegisterCommand('dance', function()
    dancing = not dancing
    if not dancing then return end
    CreateThread(function()
        while dancing do
            Wait(0)
            DrawRect(0.5, 0.95, 0.1, 0.02, 255, 255, 255, 120)
        end
    end)
end, false)

local function pack()
    if bag then return end
    RequestModel(MODEL)
    local stop = GetGameTimer() + 5000
    while not HasModelLoaded(MODEL) and GetGameTimer() < stop do Wait(50) end
    if not HasModelLoaded(MODEL) then return end
    bag = CreateObject(MODEL, DESK.x, DESK.y, DESK.z, false, false, false)
    SetModelAsNoLongerNeeded(MODEL)
end

CreateThread(function()
    while true do
        local near = #(GetEntityCoords(PlayerPedId()) - DESK) < 2.0
        if near and IsControlJustPressed(0, 38) then pack() end
        Wait(near and 0 or 500)
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    if bag and DoesEntityExist(bag) then DeleteEntity(bag) end
end)

local open, count = false, 0

local function show(on)
    open = on
    SetNuiFocus(on, on)
    SendNUIMessage({ action = on and 'open' or 'close', count = count })
end

RegisterCommand('counter', function() show(true) end, false)

RegisterNUICallback('close', function(_, cb)
    show(false)
    cb({})
end)

RegisterNUICallback('add', function(data, cb)
    Wait(100)
    count = count + data.by
    SendNUIMessage({ action = 'count', count = count })
    cb({ count = count })
end)

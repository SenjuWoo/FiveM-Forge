SendNUIMessage({ action = 'early' })

RegisterCommand('broken', function()
    SetNuiFocus(true, true)
    SendNUIMessage({ action = 'open' })
end, false)

RegisterNUICallback('silent', function(_, cb) cb() end)
RegisterNUICallback('forgets', function() end)
RegisterNUICallback('close', function(_, cb)
    SendNUIMessage({ action = 'close' })
    cb({})
end)

local shown ---@type integer? the menu on screen

RegisterNetEvent('{{name}}:menu', function(token, data)
    if not data then
        if shown == token then Page.hide() end
        return
    end
    if shown == token then return Page.send('update', data) end
    if Page.open then
        Page.hide()
        Wait(50)
    end
    shown = token
    local function closed()
        TriggerServerEvent('{{name}}:menuClosed', token)
        if shown == token then shown = nil end
    end
    if not Page.show({ view = 'menu', data = data }, closed) then closed() end
end)

RegisterNUICallback('menuPick', function(picked, cb)
    cb({})
    if shown then TriggerServerEvent('{{name}}:menuPick', shown, picked.id, picked.value) end
end)

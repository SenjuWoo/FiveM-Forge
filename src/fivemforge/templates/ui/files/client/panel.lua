-- The list comes from the server: a client only knows the players around it.
local function request()
    TriggerServerEvent('{{name}}:players')
end

RegisterCommand('{{ident}}', function()
    if Page.open then return Page.hide() end
    if Page.show({ me = GetPlayerServerId(PlayerId()) }) then request() end
end, false)
RegisterKeyMapping('{{ident}}', locale('key_name'), 'keyboard', Config.Key)

RegisterNUICallback('refresh', function(_, cb)
    request()
    cb({})
end)

RegisterNetEvent('{{name}}:players', function(players, slots)
    if Page.open then Page.send('players', { players = players, slots = slots }) end
end)

-- For servers without a notification script: the game's own message above the map.
RegisterNetEvent('{{name}}:bridge:notify', function(message)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(message)
    EndTextCommandThefeedPostTicker(false, true)
end)

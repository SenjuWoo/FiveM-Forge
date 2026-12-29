-- The page shows what this sends, and nothing here changes the game. Add your own sections the same way.
RegisterNetEvent('{{name}}:players', function()
    local src = source
    if not Guard.allow(src, 'players', 0.5, 4) then return end

    local players = {}
    for i, id in ipairs(GetPlayers()) do
        players[i] = { id = tonumber(id), name = GetPlayerName(id), ping = GetPlayerPing(id) }
    end
    TriggerClientEvent('{{name}}:players', src, players, GetConvarInt('sv_maxclients', 48))
end)

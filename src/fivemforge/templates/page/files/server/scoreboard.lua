-- Puts the board together when somebody looks at it, at most once a second for everybody.
local extra, tiles, title = {}, {}, nil ---@type table<integer, table<string, string|number>>, table<string, integer>, string?
local board, made = nil, -1000 ---@type table?, integer

---@return table
local function build()
    if board and GetGameTimer() - made < 1000 then return board end

    local players = {}
--@if framework!=standalone
    local duty = {}
--@end
    for i, id in ipairs(GetPlayers()) do
        local src = tonumber(id) ---@cast src integer
        local row = { id = src, name = GetPlayerName(id), ping = GetPlayerPing(id) }
--@if framework!=standalone
        local job = Framework.job(src)
        row.name = Framework.charName(src) or row.name
        row.job = job and job.label
        if job and job.duty then duty[job.name] = (duty[job.name] or 0) + 1 end
--@end
        for key, value in pairs(extra[src] or {}) do row[key] = value end
        players[i] = row
    end

    local counts = {}
    for _, tile in ipairs(Config.Tiles) do
--@if framework=standalone
        counts[tile.id] = tiles[tile.id] or 0
--@else
        counts[tile.id] = tiles[tile.id] or 0
        for _, job in ipairs(tile.jobs) do counts[tile.id] = counts[tile.id] + (duty[job] or 0) end
--@end
    end
    board, made = { players = players, slots = GetConvarInt('sv_maxclients', 48), tiles = counts, title = title }, GetGameTimer()
    return board
end

RegisterNetEvent('{{name}}:look', function()
    local src = source
    if Guard.allow(src, 'look', 1, 4) then TriggerClientEvent('{{name}}:board', src, build()) end
end)

---A value of a player in a column of your own: exports['{{name}}']:set(src, 'kills', 12); nil takes it away
exports('set', function(src, column, value)
    extra[src] = extra[src] or {}
    extra[src][column] = value
end)

---The number on a tile: exports['{{name}}']:tile('police', 3)
exports('tile', function(id, count)
    tiles[id] = count
end)

---The title for everybody: exports['{{name}}']:title('Round 3'); nil gives back the one of the config
exports('title', function(text)
    title = text
end)

AddEventHandler('playerDropped', function()
    extra[source] = nil
end)

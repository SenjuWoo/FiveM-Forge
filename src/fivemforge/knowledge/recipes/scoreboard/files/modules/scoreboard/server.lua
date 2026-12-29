local config <const> = Config.Scoreboard

---@param jobs string[]
---@return integer
local function working(jobs)
    local count = 0
    for _, job in ipairs(jobs) do count = count + Framework.onDuty(job) end
    return count
end

---@param src integer
---@param tab string
---@return MenuData
local function window(src, tab)
    local players, rows = GetPlayers(), {}
    if tab == 'people' then
        for i, player in ipairs(players) do
            local id = tonumber(player) --[[@as integer]]
            local name = config.names == 'character' and Framework.charName(id)
            rows[i] = { title = name or ('ID %d'):format(id), plate = name and tostring(id) or nil, button = false }
        end
    else
        for i, service in ipairs(config.services) do
            local count = working(service.jobs)
            rows[i] = { title = locale(service.label), plate = config.exact and tostring(count) or locale(count > 0 and 'scoreboard_yes' or 'scoreboard_no'), button = false }
        end
        for _, entry in ipairs(config.possible) do
            local ok = Can.check(src, entry.needs)
            rows[#rows + 1] = { title = locale(entry.label), plate = locale(ok and 'scoreboard_yes' or 'scoreboard_no'), button = false }
        end
    end
    return {
        title = locale('scoreboard_title'), text = locale('scoreboard_count', #players, GetConvarInt('sv_maxclients', 48)), rows = rows, tab = tab,
        tabs = config.names ~= 'none' and { { id = 'town', label = locale('scoreboard_town') }, { id = 'people', label = locale('scoreboard_people') } } or nil,
    }
end

RegisterCommand(config.command, function(src)
    if src == 0 or not Guard.allow(src, 'players', 1, 3) then return end
    Menu.show(src, window(src, 'town'), function(_, tab) return window(src, tab --[[@as string]]) end)
end, false)

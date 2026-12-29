-- Finds the players for a scene, asks them, and tells everybody near to play it. A client can only agree to a question it was
-- asked, and leave the scene it is in: which scene, where, and with whom is decided here.

---@class Running
---@field name string
---@field starter integer
---@field cast table<string, integer|false>
---@field asked table<integer, string> players who have not answered yet, and their role
---@field viewers integer[]
---@field begun boolean

local running = {} ---@type table<integer, Running>
local busy = {} ---@type table<integer, integer> player -> key of the scene
local count = 0

---@param src integer 0 is the console
---@param key string
---@param ... string|number
local function tell(src, key, ...)
    if src == 0 then print(locale(key, ...)) else TriggerClientEvent('{{name}}:told', src, key, ...) end
end

---@param src integer
---@return boolean alive and on foot
local function fit(src)
    local ped = GetPlayerPed(src)
    return ped ~= 0 and GetEntityHealth(ped) > 0 and GetVehiclePedIsIn(ped, false) == 0
end

---@param src integer
---@return boolean
local function able(src) return not busy[src] and fit(src) end

---@param key integer
local function stop(key)
    local play = running[key]
    if not play then return end
    running[key] = nil
    for player, scene in pairs(busy) do
        if scene == key then busy[player] = nil end
    end
    for _, viewer in ipairs(play.viewers) do TriggerClientEvent('{{name}}:stop', viewer, key) end
end

---@param key integer
local function begin(key)
    local play = running[key]
    if not play or play.begun then return end

    for player in pairs(play.asked) do busy[player] = nil end
    play.asked, play.begun = {}, true
    local scene, ped = Config.Scenes[play.name], GetPlayerPed(play.starter)
    if not fit(play.starter) then return stop(key) end
    for id, player in pairs(play.cast) do -- who agreed may have walked away or died while the others were asked
        if player and not (fit(player) and Guard.near(player, GetEntityCoords(ped), Config.Reach + 2.0, GetPlayerRoutingBucket(play.starter))) then
            play.cast[id], busy[player] = false, nil
        end
    end
    for _, role in ipairs(scene.roles) do
        if not play.cast[role.id] and not role.ped then
            tell(play.starter, 'missing', locale('role_' .. role.id))
            return stop(key)
        end
    end

    local at = GetEntityCoords(ped)
    for _, id in ipairs(GetPlayers()) do
        local player = tonumber(id) --[[@as integer]]
        if Guard.near(player, at, Config.Range, GetPlayerRoutingBucket(play.starter)) then
            play.viewers[#play.viewers + 1] = player
            TriggerClientEvent('{{name}}:play', player, key, play.name, vector4(at.x, at.y, at.z, GetEntityHeading(ped)), play.cast)
        end
    end
    SetTimeout(Config.LoadMs + math.floor(scene.seconds * 1000), function() stop(key) end)
end

---The players in reach who can take a role, the nearest first.
---@param src integer
---@return integer[]
local function near(src)
    local here, found = GetEntityCoords(GetPlayerPed(src)), {}
    for _, id in ipairs(GetPlayers()) do
        local player = tonumber(id) --[[@as integer]]
        if player ~= src and able(player) and Guard.near(player, here, Config.Reach, GetPlayerRoutingBucket(src)) then
            found[#found + 1] = { id = player, away = #(GetEntityCoords(GetPlayerPed(player)) - here) }
        end
    end
    table.sort(found, function(a, b) return a.away < b.away end)
    for i, player in ipairs(found) do found[i] = player.id end
    return found
end

---@param src integer the player of the first role
---@param name string
---@param alone? boolean NPCs take the other roles
---@return integer? key
local function start(src, name, alone)
    local scene = Config.Scenes[name]
    if not scene then return tell(src, 'unknown', name) end
    if not able(src) then return tell(src, 'not_now') end

    count = count + 1
    local key, others = count, alone and {} or near(src)
    local play = { name = name, starter = src, cast = {}, asked = {}, viewers = {}, begun = false }
    running[key], busy[src] = play, key
    for i, role in ipairs(scene.roles) do
        local player = others[i - 1]
        play.cast[role.id] = i == 1 and src or false
        if i > 1 and player then
            play.asked[player], busy[player] = role.id, key
            TriggerClientEvent('{{name}}:asked', player, Names.of(src), name, role.id)
        end
    end

    if next(play.asked) then
        tell(src, 'waiting')
        SetTimeout(Config.AskSeconds * 1000, function() begin(key) end)
    else
        begin(key)
    end
    return running[key] and key
end

RegisterNetEvent('{{name}}:yes', function()
    local src = source
    local key = busy[src]
    local play = key and running[key]
    local role = play and play.asked[src]
    if not role then return end

    play.asked[src] = nil
    local ped = GetPlayerPed(play.starter)
    if ped ~= 0 and Guard.near(src, GetEntityCoords(ped), Config.Reach + 2.0, GetPlayerRoutingBucket(play.starter)) then play.cast[role] = src else busy[src] = nil end
    if not next(play.asked) then begin(key) end
end)

---@param src integer
local function leave(src)
    local key = busy[src]
    local play = key and running[key]
    if not play then return end
    if play.asked[src] then -- did not answer yet: the others go on without them
        play.asked[src], busy[src] = nil, nil
        if not next(play.asked) then begin(key) end
    else
        stop(key)
    end
end

RegisterNetEvent('{{name}}:leave', function() leave(source) end)
AddEventHandler('playerDropped', function()
    leave(source)
    busy[source] = nil
end)

RegisterCommand(Config.Command, function(src, args)
    if src == 0 then return tell(0, 'only_players') end
    if args[1] == 'stop' then return leave(src) end
    if not args[1] then
        local names = {}
        for name in pairs(Config.Scenes) do names[#names + 1] = name end
        table.sort(names)
        return tell(src, 'list', table.concat(names, ', '))
    end
    if Guard.allow(src, 'start', 0.2, 3) then start(src, args[1]:lower(), args[2] == 'alone') end
end, Config.Restricted)

-- For other scripts, such as a job that starts the scene itself: exports['{{name}}']:start(source, 'cuffing')
exports('start', start)
exports('stop', stop)

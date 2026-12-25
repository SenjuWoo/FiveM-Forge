-- Commands for staff. ACE lines in server.cfg decide who may use each one; the server console may use those that need no body.
local MAX_RADIUS <const> = 50.0 -- metres /dv clears at most

---@type table<integer, { coords: vector3, bucket: integer }> where a player stood before staff moved it
local before = {}
local frozen = {} ---@type table<integer, boolean>

---@param src integer
---@param text string
local function say(src, text)
    if src == 0 then return print(text) end
    TriggerClientEvent('chat:addMessage', src, { color = { 255, 170, 0 }, args = { 'Staff', text } })
end

---The player a command names. When there is none, the caller is told and nil comes back.
---@param src integer
---@param arg string?
---@return integer?
local function target(src, arg)
    local id = math.tointeger(tonumber(arg) or 0)
    if id and id > 0 and GetPlayerName(id) then return id end
    say(src, ('There is no player with the id %s.'):format(arg or '?'))
end

---@param id integer
---@param coords vector3
---@param bucket integer
local function move(id, coords, bucket)
    local ped = GetPlayerPed(id)
    before[id] = { coords = GetEntityCoords(ped), bucket = GetPlayerRoutingBucket(id) }
    if before[id].bucket ~= bucket then SetPlayerRoutingBucket(id, bucket) end
    SetEntityCoords(ped, coords.x, coords.y, coords.z, false, false, false, false)
end

---@param name string
---@param needsBody boolean the console has no body to teleport
---@param fn fun(src: integer, args: string[]): string? what was done, for the log
local function command(name, needsBody, fn)
    for _, other in ipairs(GetRegisteredCommands()) do
        if other.name == name and other.resource ~= GetCurrentResourceName() then return print(('/%s exists already, so the one of this script stays off.'):format(name)) end
    end
    RegisterCommand(name, function(src, args)
        if src == 0 and needsBody then return print(('/%s works in the game only.'):format(name)) end

        local done = fn(src, args)
        if done then print(('[staff] %s %s'):format(src == 0 and 'console' or ('%s [%d]'):format(GetPlayerName(src), src), done)) end
    end, true) -- restricted: needs the ace command.<name>
end

command('goto', true, function(src, args)
    local id = target(src, args[1])
    if not id then return end

    move(src, GetEntityCoords(GetPlayerPed(id)), GetPlayerRoutingBucket(id))
    return ('went to %s [%d]'):format(GetPlayerName(id), id)
end)

command('bring', true, function(src, args)
    local id = target(src, args[1])
    if not id then return end

    move(id, GetEntityCoords(GetPlayerPed(src)), GetPlayerRoutingBucket(src))
    return ('brought %s [%d]'):format(GetPlayerName(id), id)
end)

-- /return puts the caller back, /return 12 the player 12.
command('return', true, function(src, args)
    local id = args[1] and target(src, args[1]) or not args[1] and src
    if not id then return end

    local place = before[id]
    if not place then return say(src, 'Nobody moved this player.') end
    move(id, place.coords, place.bucket)
    before[id] = nil
    return ('sent %s [%d] back'):format(GetPlayerName(id), id)
end)

command('freeze', false, function(src, args)
    local id = target(src, args[1])
    if not id then return end

    frozen[id] = not frozen[id] or nil
    FreezeEntityPosition(GetPlayerPed(id), frozen[id] == true)
    return ('%s %s [%d]'):format(frozen[id] and 'froze' or 'released', GetPlayerName(id), id)
end)

-- /dv deletes the vehicle you sit in; /dv 20 every vehicle without a driver within 20 metres.
command('dv', true, function(src, args)
    local ped = GetPlayerPed(src)
    local own = GetVehiclePedIsIn(ped, false)
    if own ~= 0 and not args[1] then
        DeleteEntity(own)
        return 'deleted the vehicle they sat in'
    end

    local here, bucket = GetEntityCoords(ped), GetPlayerRoutingBucket(src)
    local radius, count = math.min(tonumber(args[1]) or 5.0, MAX_RADIUS), 0
    for _, vehicle in ipairs(GetAllVehicles()) do
        local near = #(GetEntityCoords(vehicle) - here) <= radius and GetEntityRoutingBucket(vehicle) == bucket
        if near and GetPedInVehicleSeat(vehicle, -1) == 0 then
            DeleteEntity(vehicle)
            count = count + 1
        end
    end
    say(src, ('%d vehicles deleted.'):format(count))
    return ('deleted %d vehicles within %.0f m'):format(count, radius)
end)

command('announce', false, function(src, args)
    local text = table.concat(args, ' ')
    if text == '' then return say(src, 'Usage: /announce <text>') end

    TriggerClientEvent('chat:addMessage', -1, { color = { 255, 80, 80 }, multiline = true, args = { 'Server', text } })
    return ('announced: %s'):format(text)
end)

AddEventHandler('playerDropped', function()
    before[source], frozen[source] = nil, nil
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for id in pairs(frozen) do FreezeEntityPosition(GetPlayerPed(id), false) end
end)

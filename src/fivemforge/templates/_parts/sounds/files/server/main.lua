-- Other server scripts call the exports; clients cannot start a sound for anyone else.
--   exports['{{name}}']:playAt(name, coords)     heard by everyone in range
--   exports['{{name}}']:playOn(name, entity)     follows a ped, vehicle or object
--   exports['{{name}}']:playFor(name, player)    only this player
--   local id = exports['{{name}}']:loopAt(name, coords), or :loopOn(name, entity); then exports['{{name}}']:stop(id)

local LOOPS <const> = '{{name}}:loops'

local function soundOf(name, loop)
    local sound = Sounds[name]
    if not sound then error(('there is no sound %q in {{name}}'):format(tostring(name)), 3) end
    if loop and not sound.loop then error(('%s is not a loop: name its file %s_loop.wav and build again'):format(name, name), 3) end
    return sound
end

local function send(name, at, bucket, coords, net)
    local reach = soundOf(name).distance + 10.0
    local heard = 0
    for _, id in ipairs(GetPlayers()) do
        local ped = GetPlayerPed(id)
        if ped ~= 0 and GetPlayerRoutingBucket(id) == bucket and #(GetEntityCoords(ped) - at) < reach then
            TriggerClientEvent('{{name}}:play', id, name, coords, net)
            heard = heard + 1
        end
    end
    return heard
end

---@param bucket? integer routing bucket, 0 when left out
---@return integer players that hear it
local function playAt(name, coords, bucket)
    local at = vector3(coords.x, coords.y, coords.z)
    return send(name, at, bucket or 0, at)
end

---@return integer players that hear it
local function playOn(name, entity)
    if not DoesEntityExist(entity) then return 0 end
    return send(name, GetEntityCoords(entity), GetEntityRoutingBucket(entity), nil, NetworkGetNetworkIdFromEntity(entity))
end

local function playFor(name, player)
    soundOf(name)
    TriggerClientEvent('{{name}}:play', player, name)
end

-- ---- loops: kept in global state, so players who join or come near later hear them too ---------------------

local loops = {}
local owners = {} ---@type table<string, { resource: string, entity?: integer }>
local count = 0

local function publish() GlobalState[LOOPS] = next(loops) and loops or nil end

local function add(loop, entity)
    count = count + 1
    local key = ('l%d'):format(count)
    loops[key] = loop
    owners[key] = { resource = GetInvokingResource() or GetCurrentResourceName(), entity = entity }
    publish()
    return key
end

---@return string id
local function loopAt(name, coords)
    soundOf(name, true)
    return add({ sound = name, coords = vector3(coords.x, coords.y, coords.z) })
end

---@return string? id
local function loopOn(name, entity)
    soundOf(name, true)
    if not DoesEntityExist(entity) then return end
    return add({ sound = name, net = NetworkGetNetworkIdFromEntity(entity) }, entity)
end

local function stopWhere(test)
    local found = false
    for key, owner in pairs(owners) do
        if test(key, owner) then
            loops[key], owners[key], found = nil, nil, true
        end
    end
    if found then publish() end
    return found
end

---@return boolean stopped
local function stop(id)
    return stopWhere(function(key) return key == id end)
end

AddEventHandler('entityRemoved', function(entity)
    if next(owners) then stopWhere(function(_, owner) return owner.entity == entity end) end
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then
        GlobalState[LOOPS] = nil
    else
        stopWhere(function(_, owner) return owner.resource == name end)
    end
end)

exports('playAt', playAt)
exports('playOn', playOn)
exports('playFor', playFor)
exports('loopAt', loopAt)
exports('loopOn', loopOn)
exports('stop', stop)

-- /{{name}} <sound>: listen to it where you stand; a loop stops after ten seconds. Needs the ace command.{{name}}
RegisterCommand('{{name}}', function(source, args)
    local sound = Sounds[args[1] or '']
    if source == 0 or not sound then
        local names = {}
        for name in pairs(Sounds) do names[#names + 1] = name end
        table.sort(names)
        return print(('sounds: %s'):format(table.concat(names, ', ')))
    end
    local ped = GetPlayerPed(source)
    if not sound.loop then return playOn(args[1], ped) end
    local id = loopOn(args[1], ped)
    SetTimeout(10000, function() stop(id) end)
end, true)

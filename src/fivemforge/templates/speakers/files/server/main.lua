-- Which speaker plays what. Clients read it from global state, so players who come later know it too.
--   local id = exports['{{name}}']:play('RADIO_02_POP', coords)     a speaker, for everyone who comes near
--   exports['{{name}}']:tune(id, 'RADIO_01_CLASS_ROCK')             another station, or 'OFF'
--   exports['{{name}}']:stop(id)

local STATE <const> = '{{name}}:speakers'

local speakers = {} ---@type table<string, { station: string, at: vector3, heading: number, prop?: integer }>
local owners = {} ---@type table<string, { player?: integer, resource?: string, dj?: vector3, ace?: string }>
local count = 0

local function publish() GlobalState[STATE] = speakers end

local function station(name)
    if type(name) ~= 'string' or not (name == 'OFF' or name:find('^RADIO_[%w_]+$')) then
        error(('%s is no station: RADIO_... or OFF'):format(tostring(name)), 3)
    end
    return name
end

local function add(name, at, heading, prop, owner)
    count = count + 1
    local id = ('s%d'):format(count)
    speakers[id] = { station = name, at = at, heading = heading or 0.0, prop = prop }
    owners[id] = owner
    publish()
    return id
end

local function remove(id)
    if not speakers[id] then return false end
    speakers[id], owners[id] = nil, nil
    publish()
    return true
end

local function removeWhere(test)
    for id, owner in pairs(owners) do
        if test(owner) then remove(id) end
    end
end

local function following(name)
    for i, known in ipairs(Config.stations) do
        if known == name then return Config.stations[i % #Config.stations + 1] end
    end
    return Config.stations[1]
end

local function tune(id, name)
    if not speakers[id] then return false end
    speakers[id].station = name
    publish()
    return true
end

---@param name string RADIO_... of the game or of an own radio resource
---@param coords vector3|vector4 with a heading as the fourth number
---@param prop? integer|string a model to put there; nothing: only the sound
---@return string id
local function play(name, coords, prop)
    return add(station(name), vector3(coords.x, coords.y, coords.z), type(coords) == 'vector4' and coords.w or 0.0,
        type(prop) == 'string' and joaat(prop) or prop, { resource = GetInvokingResource() })
end

for _, place in ipairs(Config.places) do
    add(station(place.station), place.at, place.heading, place.prop, { dj = place.dj, ace = place.ace })
end

-- The DJ at the desk: the server looks who it is and where he stands.
RegisterNetEvent('{{name}}:next', function(id)
    local src = source
    local owner = type(id) == 'string' and owners[id]
    if not owner or not owner.dj or not Guard.allow(src, 'next', 1, 2) then return end
    if not Guard.near(src, owner.dj, 3.0) or owner.ace and not IsPlayerAceAllowed(src, owner.ace) then return end
    tune(id, following(speakers[id].station))
end)

if Config.box then
    local function boxesOf(player)
        local mine, all = {}, 0
        for id, owner in pairs(owners) do
            if owner.player then
                all = all + 1
                if owner.player == player then mine[#mine + 1] = id end
            end
        end
        return mine, all
    end

    RegisterCommand(Config.box.command, function(src, args)
        if src == 0 or not Guard.allow(src, 'box', 0.5, 3) then return end
        local mine, all = boxesOf(src)
        local ped = GetPlayerPed(src)
        local here = GetEntityCoords(ped)
        for _, id in ipairs(mine) do
            if #(speakers[id].at - here) < 3.0 then
                if args[1] == 'next' then
                    tune(id, following(speakers[id].station))
                else
                    remove(id)
                end
                return
            end
        end
        if args[1] == 'next' or #mine >= Config.box.each or all >= Config.box.all or GetVehiclePedIsIn(ped, false) ~= 0 then return end
        local heading = GetEntityHeading(ped)
        local ahead = vector3(-math.sin(math.rad(heading)), math.cos(math.rad(heading)), -1.0) -- the middle of a ped is a metre above the ground
        add(Config.stations[1], here + ahead, heading, Config.box.prop, { player = src })
    end, false)

    AddEventHandler('playerDropped', function()
        local src = source
        removeWhere(function(owner) return owner.player == src end)
    end)
end

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then
        GlobalState[STATE] = nil
    else
        removeWhere(function(owner) return owner.resource == name end)
    end
end)

exports('play', play)
exports('tune', function(id, name) return tune(id, station(name)) end)
exports('stop', remove)

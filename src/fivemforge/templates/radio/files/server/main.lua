-- Decides what plays where. Players get the id of a station and when it started, never an address to open.
local STATE = '{{ident}}'

local stations = {} ---@type table<string, true>
for _, station in ipairs(Config.Stations) do stations[station.id] = true end

local speakers = {} ---@type table<string, { station: string, since: integer }>
local vehicles = {} ---@type table<integer, true> the vehicles with a radio on

---@param station string|false|nil
---@return { station: string, since: integer }?
local function broadcast(station)
    if station then return { station = station, since = os.time() } end
end

---Turns a speaker of the config on or off.
---@param name string
---@param station string|false|nil nil or false is off
---@return boolean done false for a speaker or station that does not exist
local function setSpeaker(name, station)
    if not Config.Speakers[name] or (station and not stations[station]) then return false end

    speakers[name] = broadcast(station)
    GlobalState:set(STATE, speakers, true)
    return true
end

---Turns the radio of a vehicle on or off.
---@param vehicle integer the handle on the server
---@param station string|false|nil nil or false is off
---@return boolean done
local function setVehicle(vehicle, station)
    if not DoesEntityExist(vehicle) or GetEntityType(vehicle) ~= 2 or (station and not stations[station]) then return false end

    vehicles[vehicle] = station and true or nil
    Entity(vehicle).state:set(STATE, broadcast(station), true)
    return true
end

exports('setSpeaker', setSpeaker)
exports('setVehicle', setVehicle)

RegisterNetEvent('{{name}}:station', function(station)
    local src = source
    if station ~= false and type(station) ~= 'string' then return end
    if not Guard.allow(src, 'station', 2, 4) then return end

    local ped = GetPlayerPed(src)
    local vehicle = ped ~= 0 and GetVehiclePedIsIn(ped, false) or 0
    if vehicle == 0 or GetPedInVehicleSeat(vehicle, -1) ~= ped then return end
    setVehicle(vehicle, station)
end)

-- Restricted: `add_ace group.admin command.{{ident}} allow` in server.cfg lets the admins use it.
RegisterCommand('{{ident}}', function(src, args)
    local name, station = args[1], args[2]
    if name and station and setSpeaker(name, station ~= 'off' and station) then return end
    if src == 0 then print('usage: {{ident}} <speaker> <station|off>') end
end, true)

AddEventHandler('entityRemoved', function(entity) vehicles[entity] = nil end)

-- States outlive the resource: without this a restart would leave radios on that nobody can turn off.
AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end

    GlobalState:set(STATE, nil, true)
    for vehicle in pairs(vehicles) do
        if DoesEntityExist(vehicle) then Entity(vehicle).state:set(STATE, nil, true) end
    end
end)

for name, speaker in pairs(Config.Speakers) do
    if speaker.station and not setSpeaker(name, speaker.station) then
        print(('^3speaker %s: config/shared.lua has no station %s^7'):format(name, speaker.station))
    end
end

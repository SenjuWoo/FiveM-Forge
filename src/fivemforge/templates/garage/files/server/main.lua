--@if framework!=own
-- The vehicles this script brought out, by the plate they are saved under. The plate on the vehicle proves nothing: a client writes it,
-- and a cheater changes it. The list is also kept in a GlobalState that never leaves the server, so it outlives a restart of this script.
local OUT <const> = '{{name}}:out'
local out = {} ---@type table<string, integer>
for plate, netId in pairs(GlobalState[OUT] or {}) do
    local vehicle = NetworkGetEntityFromNetworkId(netId)
    if vehicle ~= 0 and DoesEntityExist(vehicle) then out[plate] = vehicle end
end

local function remember()
    local list = {}
    for plate, vehicle in pairs(out) do
        if DoesEntityExist(vehicle) then list[plate] = NetworkGetNetworkIdFromEntity(vehicle) end
    end
    GlobalState:set(OUT, list, false)
end

---@return table<string, integer> vehicles that exist right now, by plate
local function onTheRoad()
    local list = {}
    for _, vehicle in ipairs(GetAllVehicles()) do list[Vehicles.trim(GetVehicleNumberPlateText(vehicle) or '')] = vehicle end
    for plate, vehicle in pairs(out) do list[plate] = vehicle end
    return list
end

---@param vehicle integer
---@return string? plate nil when it carries the plate of another vehicle that is out
local function plateOf(vehicle)
    for plate, other in pairs(out) do
        if other == vehicle then return plate end
    end
    local plate = Vehicles.trim(GetVehicleNumberPlateText(vehicle) or '')
    return not out[plate] and plate or nil
end

AddEventHandler('entityRemoved', function(entity)
    for plate, vehicle in pairs(out) do
        if vehicle == entity then
            out[plate] = nil
            remember()
        end
    end
end)

--@end
---@param src integer
---@param garageId any
---@param field 'take'|'store'
---@param distance number
---@return Garage?
local function garageAt(src, garageId, field, distance)
    local garage = type(garageId) == 'string' and Config.Garages[garageId]
    return garage and Guard.near(src, garage[field], distance) and garage or nil
end

--@if framework=own
---The vehicles of a player as this garage shows them.
--@else
---The vehicles of a player as this garage shows them. A vehicle that is out but does not exist is 'lost'.
--@end
---@param owner string
---@param garageId string
---@return OwnedVehicle[]
local function listFor(owner, garageId)
--@if framework=own
    local list = {}
--@else
    local list, exists = {}, onTheRoad()
--@end
    for _, vehicle in ipairs(Vehicles.list(owner)) do
--@if framework!=own
        if vehicle.state == 'out' and not exists[vehicle.plate] then vehicle.state = 'lost' end
--@end
        if vehicle.state ~= 'garaged' or Config.Shared or not vehicle.garage or vehicle.garage == garageId then list[#list + 1] = vehicle end
    end
    return list
end

---@param garage Garage
---@return vector4?
local function freeSpawn(garage)
    for _, spawn in ipairs(garage.spawns) do
        if not lib.getClosestVehicle(spawn.xyz, 3.0) then return spawn end
    end
end

--@if framework=own
---@param src integer
---@param owner string
---@param plate string
---@param spawn vector4
---@return boolean
local function spawnFor(src, owner, plate, spawn)
    local vehicle, props = Vehicles.bringOut(owner, plate, spawn)
    if not vehicle then return false end

    if props.fuelLevel then Entity(vehicle).state:set('fuel', props.fuelLevel, true) end
--@else
---@param src integer
---@param data { model: integer, type: string, props: table }
---@param plate string
---@param spawn vector4
---@return boolean
local function spawnFor(src, data, plate, spawn)
    local vehicle = CreateVehicleServerSetter(data.model, data.type, spawn.x, spawn.y, spawn.z, spawn.w)
    local giveUpAt = GetGameTimer() + 5000
    while not DoesEntityExist(vehicle) do
        if GetGameTimer() > giveUpAt then return false end
        Wait(50)
    end

    out[plate] = vehicle
    remember()
    SetVehicleNumberPlateText(vehicle, plate)
    data.props.plate = plate
    lib.setVehicleProperties(vehicle, data.props) -- colours, tuning and damage; the client that owns the vehicle applies them
    if data.props.fuelLevel then Entity(vehicle).state:set('fuel', data.props.fuelLevel, true) end
--@end
    SetPedIntoVehicle(GetPlayerPed(src), vehicle, -1)
--@if framework=qbox
    if GetResourceState('qbx_vehiclekeys') == 'started' then exports.qbx_vehiclekeys:GiveKeys(src, vehicle) end
--@end
--@if framework=qbcore
    if GetResourceState('qb-vehiclekeys') == 'started' then exports['qb-vehiclekeys']:GiveKeys(src, plate) end
--@end
    TriggerEvent('{{name}}:spawned', src, vehicle, plate)
    return true
end

---@return { list: OwnedVehicle[], recoverPrice: integer }?
lib.callback.register('{{name}}:list', function(src, garageId)
    local owner = Guard.allow(src, 'list', 1, 3) and Framework.charId(src)
    if not owner or not garageAt(src, garageId, 'take', Config.Distance + 3.0) then return nil end
    return { list = listFor(owner, garageId), recoverPrice = Config.RecoverPrice }
end)

---@param src integer
---@param owner string
---@param garageId string
---@param garage Garage
---@param plate string
---@return string result a key in locales/
local function take(src, owner, garageId, garage, plate)
    local wanted
    for _, vehicle in ipairs(listFor(owner, garageId)) do
        if vehicle.plate == plate then wanted = vehicle end
    end
    if not wanted then return 'refused' end
    if wanted.state == 'out' or wanted.state == 'impounded' then return wanted.state end

    local spawn = freeSpawn(garage)
    if not spawn then return 'blocked' end

    local fee = wanted.state == 'lost' and Config.RecoverPrice or 0
    if fee > 0 and not Framework.removeMoney(src, 'bank', fee, '{{name}} recovery') then return 'no_money' end

--@if framework=own
    if spawnFor(src, owner, plate, spawn) then return 'taken' end

    if fee > 0 then Framework.addMoney(src, 'bank', fee, '{{name}} refund') end
--@else
    local data = Vehicles.take(src, owner, plate, wanted.state == 'lost' and 'out' or 'garaged')
    if data and spawnFor(src, data, plate, spawn) then return 'taken' end

    if fee > 0 then Framework.addMoney(src, 'bank', fee, '{{name}} refund') end
    if data then Vehicles.put(owner, plate) end
--@end
    return 'refused'
end

---@return string result a key in locales/
lib.callback.register('{{name}}:take', function(src, garageId, plate)
    if not Guard.allow(src, 'take', 0.5, 2) then return 'slow_down' end

    local owner, garage = Framework.charId(src), garageAt(src, garageId, 'take', Config.Distance + 3.0)
    if not owner or not garage or type(plate) ~= 'string' then return 'refused' end

    local _, result = Guard.exclusive('take:' .. src, function() return take(src, owner, garageId, garage, plate) end)
    return result or 'slow_down'
end)

---Parks the vehicle the player drives. Which one it is and in what condition, the server sees for itself.
---@return string result a key in locales/
lib.callback.register('{{name}}:store', function(src, garageId)
    if not Guard.allow(src, 'store', 0.5, 2) then return 'slow_down' end

    local owner, ped = Framework.charId(src), GetPlayerPed(src)
    if not owner or not garageAt(src, garageId, 'store', Config.StoreRadius + 3.0) then return 'refused' end

    local vehicle = GetVehiclePedIsIn(ped, false)
    if vehicle == 0 or GetPedInVehicleSeat(vehicle, -1) ~= ped then return 'refused' end

--@if framework=own
    local plate = Vehicles.plateOf(owner, vehicle)
--@else
    local plate = plateOf(vehicle)
--@end
    if not plate then return 'not_yours' end

    local fuel = Entity(vehicle).state.fuel
    local stored = Vehicles.put(owner, plate, garageId, {
        engineHealth = GetVehicleEngineHealth(vehicle),
        bodyHealth = GetVehicleBodyHealth(vehicle),
        dirtLevel = GetVehicleDirtLevel(vehicle),
        fuelLevel = type(fuel) == 'number' and fuel or nil,
    })
    if not stored then return 'not_yours' end
--@if framework!=own

    if DoesEntityExist(vehicle) then DeleteEntity(vehicle) end
--@end
    return 'stored'
end)
--@if framework!=own

-- Vehicles on the road stay there when this script stops: they belong to the players. After a restart of the script
-- they are found by their plate; after a restart of the server there are none, and all are back in their garage.
MySQL.ready(function()
    if not Config.ReturnOnStart then return end

    local plates = {}
    for plate in pairs(onTheRoad()) do plates[#plates + 1] = plate end
    Vehicles.returnAll(plates)
end)
--@end

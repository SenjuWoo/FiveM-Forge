--@if framework=esx
-- Owned vehicles in ESX: the table owned_vehicles, with the properties as JSON in `vehicle`.
--@end
--@if framework=qbcore
-- Owned vehicles in QBCore: the table player_vehicles, with the properties as JSON in `mods`.
--@end
--@if framework=qbox
-- Owned vehicles in Qbox: qbx_vehicles writes the row, the table is player_vehicles.
--@end
--@if framework=ox
-- Owned vehicles in ox_core: it writes the row, spawns the vehicle and puts the properties on it.
--@end
--@if framework=own
-- Owned vehicles in {{core}}: it writes the row, spawns the vehicle and puts the properties on it.
--@end
Vehicles = {}

---@class OwnedVehicle
--@if framework=qbox,qbcore,ox,own
---@field id integer
--@end
---@field plate string
--@if framework=ox,own
---@field garage string
--@end
--@if framework=qbcore,esx

---Runs `write` with fresh plates until one is free.
---@param pattern string for lib.string.random
---@param write fun(plate: string): boolean
---@return string? plate
local function withPlate(pattern, write)
    for _ = 1, 10 do
        local plate = lib.string.random(pattern)
        if write(plate) then return plate end
    end
end
--@end
--@if framework=own

local core = exports['{{core}}']
local types = {} ---@type table<string, string> by model
for _, shop in pairs(Config.Shops) do
    for _, vehicle in ipairs(shop.vehicles) do types[vehicle.model] = vehicle.type end
end
--@end

---What CreateVehicleServerSetter needs to know besides the model.
---@param src integer
---@param model string
---@return string
function Vehicles.typeOf(src, model)
--@if framework=esx
    return exports.es_extended:getSharedObject().GetVehicleType(model, src) or 'automobile' -- asks the client of the player once per model
--@end
--@if framework=qbcore
    local info = exports['qb-core']:GetShared('Vehicles', model)
    return info and info.type or 'automobile'
--@end
--@if framework=qbox
    local info = exports.qbx_core:GetVehiclesByName(model)
    return info and info.type or 'automobile'
--@end
--@if framework=ox
    return exports.ox_core:GetVehicleNetworkType(model) or 'automobile'
--@end
--@if framework=own
    return types[model] or 'automobile'
--@end
end

---Writes a vehicle that stands in the garage.
---@param owner string
---@param model string
---@param garage string?
---@param props table
---@return OwnedVehicle? vehicle nil when it could not be written
function Vehicles.create(owner, model, garage, props)
--@if framework=esx
    local plate = withPlate('AAA 111', function(plate)
        local saved = lib.table.merge({ model = joaat(model), plate = plate }, props)
        return MySQL.update.await([[
            INSERT INTO owned_vehicles (owner, plate, vehicle, stored, parking)
            SELECT u.identifier, ?, ?, 1, ? FROM users u
            WHERE u.identifier = ? AND NOT EXISTS (SELECT 1 FROM owned_vehicles v WHERE v.plate = ?)
        ]], { plate, json.encode(saved), garage, owner, plate }) == 1
    end)
    return plate and { plate = plate }
--@end
--@if framework=qbcore
    local plate = withPlate('1AA111AA', function(plate)
        local saved = lib.table.merge({ model = joaat(model), plate = plate }, props)
        return MySQL.update.await([[
            INSERT INTO player_vehicles (license, citizenid, vehicle, hash, mods, plate, garage, state)
            SELECT p.license, p.citizenid, ?, ?, ?, ?, ?, 1 FROM players p
            WHERE p.citizenid = ? AND NOT EXISTS (SELECT 1 FROM player_vehicles v WHERE v.plate = ?)
        ]], { model, tostring(joaat(model)), json.encode(saved), plate, garage, owner, plate }) == 1
    end)
    local id = plate and MySQL.scalar.await('SELECT id FROM player_vehicles WHERE citizenid = ? AND plate = ?', { owner, plate })
    return id and { id = id, plate = plate }
--@end
--@if framework=qbox
    -- it returns nil and a reason, and a nil in front ends the list on its way through an export: the reason never arrives
    local id = exports.qbx_vehicles:CreatePlayerVehicle({ model = model, citizenid = owner, garage = garage, props = props })
    if not id then error(('qbx_vehicles wrote no %s for %s'):format(model, owner)) end
    return { id = id, plate = exports.qbx_vehicles:GetPlayerVehicle(id).props.plate }
--@end
--@if framework=ox
    local made = exports.ox_core:CreateVehicle({ model = model, owner = tonumber(owner), stored = garage, properties = props })
    exports.ox_core:CallVehicle(made.vin, 'remove') -- only the row stays; else ox_core moves it to the impound when this script stops
    return { id = made.id, plate = made.plate, garage = garage }
--@end
--@if framework=own
    local id, plate = core:createVehicle({ charId = tonumber(owner) }, model, { garage = garage, type = types[model], props = props })
    return id and { id = id, plate = plate, garage = garage } or nil
--@end
end

---@param vehicle OwnedVehicle
function Vehicles.delete(vehicle)
--@if framework=esx
    MySQL.update.await('DELETE FROM owned_vehicles WHERE plate = ?', { vehicle.plate })
--@end
--@if framework=qbcore
    MySQL.update.await('DELETE FROM player_vehicles WHERE id = ?', { vehicle.id })
--@end
--@if framework=qbox
    exports.qbx_vehicles:DeletePlayerVehicles('vehicleId', vehicle.id)
--@end
--@if framework=ox
    MySQL.update.await('DELETE FROM vehicles WHERE id = ?', { vehicle.id })
--@end
--@if framework=own
    core:deleteVehicle(vehicle.id)
--@end
end

---Puts the player at the wheel. His game has to know the vehicle first, so this is repeated until he sits.
---@param src integer
---@param vehicle integer
---@return boolean here false when the player has left
local function seat(src, vehicle)
    for _ = 1, 50 do
        local ped = GetPlayerPed(src)
        if ped == 0 then return false end
        if not DoesEntityExist(vehicle) or GetVehiclePedIsIn(ped, false) == vehicle then break end
        SetPedIntoVehicle(ped, vehicle, -1)
        Wait(100)
    end
    return true
end

---@param src integer
---@param vehicle integer
---@param plate string
local function giveKeys(src, vehicle, plate)
--@if framework=qbox
    if GetResourceState('qbx_vehiclekeys') == 'started' then exports.qbx_vehiclekeys:GiveKeys(src, vehicle) end
--@end
--@if framework=qbcore
    if GetResourceState('qb-vehiclekeys') == 'started' then exports['qb-vehiclekeys']:GiveKeys(src, plate) end
--@end
--@if framework=esx
    TriggerEvent('esx_garage:giveKeys', src, plate) -- what key scripts for ESX listen to
--@end
    TriggerEvent('{{name}}:keys', src, vehicle, plate)
end

---Brings a vehicle into the world, with the player at the wheel.
---@param src integer
---@param model string
---@param kind string
---@param place vector4
---@param props table with the plate
---@param bucket integer? routing bucket for the vehicle and the player
---@return integer? vehicle nil when it did not appear or the player has left
function Vehicles.spawn(src, model, kind, place, props, bucket)
    local vehicle = CreateVehicleServerSetter(joaat(model), kind, place.x, place.y, place.z, place.w)
    local giveUpAt = GetGameTimer() + 5000
    while not DoesEntityExist(vehicle) do
        if GetGameTimer() > giveUpAt then return nil end
        Wait(50)
    end

    if bucket then
        SetEntityRoutingBucket(vehicle, bucket)
        SetPlayerRoutingBucket(src, bucket)
    end
    SetVehicleNumberPlateText(vehicle, props.plate)
    lib.setVehicleProperties(vehicle, props) -- the client that owns the vehicle applies them
    giveKeys(src, vehicle, props.plate)
    if not seat(src, vehicle) then
        DeleteEntity(vehicle)
        return nil
    end
    return vehicle
end

---@param places vector4[]
---@return vector4?
local function freePlace(places)
    for _, place in ipairs(places) do
        if not lib.getClosestVehicle(place.xyz, 3.0) then return place end
    end
end

---Brings a vehicle from the garage to the first free place.
---@param src integer
---@param vehicle OwnedVehicle
---@param model string
---@param props table
---@param places vector4[]
---@return boolean out false when it stays in the garage
function Vehicles.bringOut(src, vehicle, model, props, places)
--@if framework=ox
    local place = freePlace(places)
    local out = place and exports.ox_core:SpawnVehicle(vehicle.id, place.xyz, place.w)
    if not out or not out.entity then return false end

    giveKeys(src, out.entity, vehicle.plate)
    if seat(src, out.entity) then return true end

    exports.ox_core:CallVehicle(out.vin, 'setStored', vehicle.garage, true)
    return false
--@else if framework=own
    local place = freePlace(places)
    local entity = place and core:spawnVehicle(vehicle.id, place)
    if not entity then return false end

    giveKeys(src, entity, vehicle.plate)
    if seat(src, entity) then return true end

    core:storeVehicle(vehicle.id, vehicle.garage)
    return false
--@else
--@if framework=esx
    local move, where = 'UPDATE owned_vehicles SET stored = ? WHERE plate = ? AND stored = ?', vehicle.plate
--@else
    local move, where = 'UPDATE player_vehicles SET state = ? WHERE id = ? AND state = ?', vehicle.id
--@end
    local kind = Vehicles.typeOf(src, model)
    if MySQL.update.await(move, { 0, where, 1 }) ~= 1 then return false end

    local place = freePlace(places)
    local entity = place and Vehicles.spawn(src, model, kind, place, lib.table.merge({ plate = vehicle.plate }, props))
    if not entity then
        MySQL.update.await(move, { 1, where, 0 })
        return false
    end
--@if framework=qbox
    Entity(entity).state:set('vehicleid', vehicle.id, false) -- how the scripts of Qbox recognise an owned vehicle
--@end
    return true
--@end
end

--@if framework=esx
-- Owned vehicles in ESX: the table owned_vehicles, with the properties as JSON in `vehicle`.
--@end
--@if framework=qbox,qbcore
-- Owned vehicles in QBCore and Qbox: the table player_vehicles, with the properties as JSON in `mods`.
--@end
--@if framework=own
-- Owned vehicles in {{core}}: it writes the row, spawns the vehicle, and knows which ones are out and which are lost.
--@else
-- Every change names the owner and the old state in its WHERE, so a vehicle cannot be taken out twice.
--@end
Vehicles = {}

---@class OwnedVehicle
---@field plate string
---@field model integer
---@field garage string?
--@if framework=own
---@field state 'garaged'|'out'|'lost'|'impounded'
--@else
---@field state 'garaged'|'out'|'impounded'
--@end
---@field engine integer percent
--@if framework!=own

---@param plate string
---@return string
local function trim(plate) return (plate:gsub('^%s+', ''):gsub('%s+$', '')) end
Vehicles.trim = trim
--@end
--@if framework=esx

---@param owner string
---@return OwnedVehicle[]
function Vehicles.list(owner)
    local rows = MySQL.query.await('SELECT plate, vehicle, stored, parking, pound FROM owned_vehicles WHERE owner = ? AND job IS NULL', { owner })
    for i, row in ipairs(rows) do
        local props = json.decode(row.vehicle)
        rows[i] = {
            plate = trim(row.plate),
            model = props.model,
            garage = row.parking,
            state = row.pound and 'impounded' or (row.stored == true or row.stored == 1) and 'garaged' or 'out',
            engine = math.floor((props.engineHealth or 1000) / 10),
        }
    end
    return rows
end

---Marks a vehicle as out and returns what is needed to spawn it, or nil when it was not there to take.
---@param src integer
---@param owner string
---@param plate string
---@param state 'garaged'|'out' the state it must be in now
---@return { model: integer, type: string, props: table }?
function Vehicles.take(src, owner, plate, state)
    local saved = MySQL.scalar.await('SELECT vehicle FROM owned_vehicles WHERE owner = ? AND TRIM(plate) = ? AND pound IS NULL', { owner, plate })
    if not saved then return nil end

    if state == 'garaged' then
        local changed = MySQL.update.await('UPDATE owned_vehicles SET stored = 0 WHERE owner = ? AND TRIM(plate) = ? AND stored = 1', { owner, plate })
        if changed ~= 1 then return nil end
    end
    local props = json.decode(saved)
    return { model = props.model, type = exports.es_extended:getSharedObject().GetVehicleType(props.model, src) or 'automobile', props = props }
end

---@param owner string
---@param plate string
---@param garage string?
---@param condition table<string, number>? new values for the saved properties
---@return boolean
function Vehicles.put(owner, plate, garage, condition)
    local saved = MySQL.scalar.await('SELECT vehicle FROM owned_vehicles WHERE owner = ? AND TRIM(plate) = ? AND stored = 0', { owner, plate })
    if not saved then return false end

    local props = lib.table.merge(json.decode(saved), condition or {})
    return MySQL.update.await('UPDATE owned_vehicles SET stored = 1, parking = COALESCE(?, parking), vehicle = ? WHERE owner = ? AND TRIM(plate) = ? AND stored = 0',
        { garage, json.encode(props), owner, plate }) == 1
end

---Puts everything back that is marked as out, except the plates that still drive around.
---@param plates string[]
function Vehicles.returnAll(plates)
    MySQL.update.await('UPDATE owned_vehicles SET stored = 1 WHERE stored = 0 AND pound IS NULL AND TRIM(plate) NOT IN (?)', { #plates > 0 and plates or { '' } })
end
--@end
--@if framework=qbox,qbcore

local STATE <const> = { [0] = 'out', [1] = 'garaged', [2] = 'impounded' }

---@param owner string
---@return OwnedVehicle[]
function Vehicles.list(owner)
    local rows = MySQL.query.await('SELECT plate, vehicle, garage, state, engine FROM player_vehicles WHERE citizenid = ?', { owner })
    for i, row in ipairs(rows) do
        rows[i] = {
            plate = trim(row.plate),
            model = joaat(row.vehicle),
            garage = row.garage,
            state = STATE[row.state] or 'impounded',
            engine = math.floor((row.engine or 1000) / 10),
        }
    end
    return rows
end

---Marks a vehicle as out and returns what is needed to spawn it, or nil when it was not there to take.
---@param src integer
---@param owner string
---@param plate string
---@param state 'garaged'|'out' the state it must be in now
---@return { model: integer, type: string, props: table }?
function Vehicles.take(src, owner, plate, state)
    local row = MySQL.single.await('SELECT id, vehicle, mods, engine, body FROM player_vehicles WHERE citizenid = ? AND TRIM(plate) = ? AND state <> 2', { owner, plate })
    if not row then return nil end

    if state == 'garaged' then
        if MySQL.update.await('UPDATE player_vehicles SET state = 0 WHERE id = ? AND state = 1', { row.id }) ~= 1 then return nil end
    end
--@if framework=qbox
    local info = exports.qbx_core:GetVehiclesByName(row.vehicle)
--@else
    local info = exports['qb-core']:GetShared('Vehicles', row.vehicle)
--@end
    local props = json.decode(row.mods or '{}') or {}
    props.plate, props.engineHealth, props.bodyHealth = plate, row.engine, row.body
    return { model = joaat(row.vehicle), type = info and info.type or 'automobile', props = props }
end

---@param owner string
---@param plate string
---@param garage string?
---@param condition table<string, number>? new values for the saved properties
---@return boolean
function Vehicles.put(owner, plate, garage, condition)
    local row = MySQL.single.await('SELECT id, mods FROM player_vehicles WHERE citizenid = ? AND TRIM(plate) = ? AND state = 0', { owner, plate })
    if not row then return false end

    condition = condition or {}
    local mods = lib.table.merge(json.decode(row.mods or '{}') or {}, condition)
    return MySQL.update.await([[
        UPDATE player_vehicles SET state = 1, garage = COALESCE(?, garage), mods = ?,
            engine = COALESCE(?, engine), body = COALESCE(?, body), fuel = COALESCE(?, fuel)
        WHERE id = ? AND state = 0
    ]], { garage, json.encode(mods), condition.engineHealth, condition.bodyHealth, condition.fuelLevel, row.id }) == 1
end

---Puts everything back that is marked as out, except the plates that still drive around.
---@param plates string[]
function Vehicles.returnAll(plates)
    MySQL.update.await('UPDATE player_vehicles SET state = 1 WHERE state = 0 AND TRIM(plate) NOT IN (?)', { #plates > 0 and plates or { '' } })
end
--@end
--@if framework=own

local core = exports['{{core}}']

---@param owner string
---@return OwnedVehicle[]
function Vehicles.list(owner)
    local list = core:getVehicles({ charId = tonumber(owner) })
    for i, vehicle in ipairs(list) do
        list[i] = {
            plate = vehicle.plate,
            model = joaat(vehicle.model),
            garage = vehicle.garage,
            state = vehicle.entity and 'out' or vehicle.garage == Config.Impound and 'impounded' or vehicle.lost and 'lost' or 'garaged',
            engine = math.floor((vehicle.props.engineHealth or 1000) / 10),
        }
    end
    return list
end

---The vehicle of an owner by its plate, or by its entity while it is out.
---@param owner string
---@param field 'plate'|'entity'
---@param value string|integer
---@return table?
local function find(owner, field, value)
    for _, vehicle in ipairs(core:getVehicles({ charId = tonumber(owner) })) do
        if vehicle[field] == value then return vehicle end
    end
end

---@param owner string
---@param vehicle integer
---@return string? plate nil when it belongs to somebody else, whatever is written on it
function Vehicles.plateOf(owner, vehicle)
    local found = find(owner, 'entity', vehicle)
    return found and found.plate
end

---@param owner string
---@param plate string
---@param spawn vector4
---@return integer? vehicle nil when it is in the world already
---@return table? props
function Vehicles.bringOut(owner, plate, spawn)
    local found = find(owner, 'plate', plate)
    local vehicle = found and core:spawnVehicle(found.id, spawn)
    if vehicle then return vehicle, found.props end
end

---Takes the vehicle out of the world too.
---@param owner string
---@param plate string
---@param garage string
---@param condition table<string, number> new values for the saved properties
---@return boolean
function Vehicles.put(owner, plate, garage, condition)
    local found = find(owner, 'plate', plate)
    return found ~= nil and core:storeVehicle(found.id, garage, lib.table.merge(found.props, condition)) == true
end
--@end

--[[
    Owned vehicles. The row says who owns a vehicle and in which garage it belongs; which ones are out in the world is
    only known here. A vehicle that disappears, or a restart, puts it back where it belongs. One that disappeared is called lost
    until it comes out again or the server restarts.
    Who may take or store a vehicle at which place, and what a lost one costs, are rules of the garage script, not of the core.
]]
Vehicles = {}

local COLUMNS = 'id, plate, character_id AS charId, group_name AS `group`, model, type, garage, props'
local PLATE_LETTERS = 'ABCDEFGHJKLMNPQRSTUVWXYZ0123456789'
local out = {} ---@type table<integer, integer> vehicle id -> entity
local lost = {} ---@type table<integer, boolean> by vehicle id: was out and vanished

local function newPlate()
    local plate = {}
    for i = 1, 8 do
        local at = math.random(#PLATE_LETTERS)
        plate[i] = PLATE_LETTERS:sub(at, at)
    end
    return table.concat(plate)
end

local function plateTaken(plate)
    return MySQL.scalar.await('SELECT id FROM {{ident}}_vehicles WHERE plate = ?', { plate }) ~= nil
end

local function describe(row)
    row.props = json.decode(row.props or '{}')
    row.entity, row.lost = out[row.id], lost[row.id] == true
    return row
end

---@param owner { charId: integer?, group: string? }
---@param model string
---@param options { garage: string, plate: string?, type: string?, props: table? }
---@return integer|false id
---@return string plateOrReason
function Vehicles.create(owner, model, options)
    local plate = options.plate and options.plate:upper():gsub('^%s+', ''):gsub('%s+$', '')
    if plate and (plate == '' or #plate > 8) then return false, 'invalid_plate' end

    return Locked({ 'plates' }, function()
        if plate then
            if plateTaken(plate) then return false, 'plate_taken' end
        else
            repeat plate = newPlate() until not plateTaken(plate)
        end

        local id = MySQL.insert.await('INSERT INTO {{ident}}_vehicles (plate, character_id, group_name, model, type, garage, props) VALUES (?, ?, ?, ?, ?, ?, ?)',
            { plate, owner.charId, owner.group, model, options.type or 'automobile', options.garage, json.encode(options.props or {}) })
        return id, plate
    end)
end

---@param id integer
---@return table? vehicle
function Vehicles.get(id)
    local row = MySQL.single.await(('SELECT %s FROM {{ident}}_vehicles WHERE id = ?'):format(COLUMNS), { id })
    return row and describe(row)
end

---@param owner { charId: integer?, group: string? }
---@return table[]
function Vehicles.of(owner)
    local column = owner.charId and 'character_id' or 'group_name'
    local rows = MySQL.query.await(('SELECT %s FROM {{ident}}_vehicles WHERE %s = ? ORDER BY id'):format(COLUMNS, column), { owner.charId or owner.group })
    for _, row in ipairs(rows) do describe(row) end
    return rows
end

---@param entity integer
---@return integer? id
function Vehicles.idOf(entity)
    return DoesEntityExist(entity) and Entity(entity).state.vehicleId or nil
end

---@param id integer
---@param coords vector4
---@return integer|false entity
---@return string? reason
function Vehicles.spawn(id, coords)
    return Locked({ 'vehicle:' .. id }, function()
        if out[id] then return false, 'already_out' end
        local vehicle = Vehicles.get(id)
        if not vehicle then return false, 'unknown_vehicle' end

        local entity = CreateVehicleServerSetter(joaat(vehicle.model), vehicle.type, coords.x, coords.y, coords.z, coords.w)
        if not DoesEntityExist(entity) then return false, 'not_created' end

        out[id], lost[id] = entity, nil
        SetVehicleNumberPlateText(entity, vehicle.plate)
        local state = Entity(entity).state
        state:set('vehicleId', id, true)
        if next(vehicle.props) then state:set('ox_lib:setVehicleProperties', vehicle.props, true) end -- its driver's client applies them
        return entity
    end)
end

---Takes a vehicle out of the world and writes where it is now.
---@param id integer
---@param garage string
---@param props table? as lib.getVehicleProperties returns it
---@return boolean ok
---@return string? reason
function Vehicles.store(id, garage, props)
    return Locked({ 'vehicle:' .. id }, function()
        local entity = out[id]
        if not entity then return false, 'not_out' end

        if props then
            MySQL.update.await('UPDATE {{ident}}_vehicles SET garage = ?, props = ? WHERE id = ?', { garage, json.encode(props), id })
        else
            MySQL.update.await('UPDATE {{ident}}_vehicles SET garage = ? WHERE id = ?', { garage, id })
        end
        out[id] = nil
        if DoesEntityExist(entity) then DeleteEntity(entity) end
        return true
    end)
end

---@param id integer
---@param owner { charId: integer?, group: string? }
---@return boolean ok
---@return string? reason
function Vehicles.setOwner(id, owner)
    return Locked({ 'vehicle:' .. id }, function()
        local rows = MySQL.update.await('UPDATE {{ident}}_vehicles SET character_id = ?, group_name = ? WHERE id = ?', { owner.charId, owner.group, id })
        if rows ~= 1 then return false, 'unknown_vehicle' end
        return true
    end)
end

---Another garage for a vehicle, which may stand in one or be out. storeVehicle does it for one that is parked.
---@param id integer
---@param garage string
---@return boolean ok
---@return string? reason
function Vehicles.setGarage(id, garage)
    return Locked({ 'vehicle:' .. id }, function()
        local rows = MySQL.update.await('UPDATE {{ident}}_vehicles SET garage = ? WHERE id = ?', { garage, id })
        if rows ~= 1 then return false, 'unknown_vehicle' end
        return true
    end)
end

---@param id integer
---@return boolean ok
---@return string? reason
function Vehicles.delete(id)
    return Locked({ 'vehicle:' .. id }, function()
        if MySQL.update.await('DELETE FROM {{ident}}_vehicles WHERE id = ?', { id }) ~= 1 then return false, 'unknown_vehicle' end
        local entity = out[id]
        out[id], lost[id] = nil, nil
        if entity and DoesEntityExist(entity) then DeleteEntity(entity) end
        return true
    end)
end

AddEventHandler('entityRemoved', function(entity)
    for id, other in pairs(out) do
        if other == entity then
            out[id], lost[id] = nil, true
            return
        end
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, entity in pairs(out) do DeleteEntity(entity) end
end)

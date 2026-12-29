---@param vehicle integer
---@return string? plate
local function plateOf(vehicle)
    local plate = GetVehicleNumberPlateText(vehicle) -- nil until a client has written the plate of a new vehicle
    return plate and plate:match('^%s*(.-)%s*$')
end

---@type BridgeScript[]
local give = {
    { 'qbx_vehiclekeys', function(src, vehicle) exports.qbx_vehiclekeys:GiveKeys(src, vehicle) end }, -- the entity, not the plate
    { 'wasabi_carlock', function(src, _, plate) return (exports.wasabi_carlock:GiveKeys(src, plate)) end },
    { 'qs-vehiclekeys', function(src, _, plate) exports['qs-vehiclekeys']:GiveKeys(src, plate) end },
    { 'qb-vehiclekeys', function(src, _, plate) exports['qb-vehiclekeys']:GiveKeys(src, plate) end },
    { 'ND_Core', builtin = true, function(src, vehicle) exports.ND_Core:giveVehicleAccess(src, vehicle, true) end },
}

---@type BridgeScript[]
local remove = {
    { 'qbx_vehiclekeys', function(src, vehicle) exports.qbx_vehiclekeys:RemoveKeys(src, vehicle) end },
    { 'wasabi_carlock', function(src, _, plate) return (exports.wasabi_carlock:RemoveKeys(src, plate)) end },
    { 'qs-vehiclekeys', function(src, _, plate) exports['qs-vehiclekeys']:RemoveKeys(src, plate) end },
    { 'qb-vehiclekeys', function(src, _, plate) exports['qb-vehiclekeys']:RemoveKeys(src, plate) end },
    { 'ND_Core', builtin = true, function(src, vehicle) exports.ND_Core:giveVehicleAccess(src, vehicle, false) end },
}

---Most key scripts remember the plate. For a vehicle you have just made pass the plate you set: it is not readable yet.
---@param src integer
---@param vehicle integer
---@param plate string?
---@return boolean given false when the vehicle is gone or has no plate, and when no key script runs
function Bridge.giveKeys(src, vehicle, plate)
    if not DoesEntityExist(vehicle) then return false end -- before its plate: natives of the server raise an error for a vehicle that is gone
    plate = plate or plateOf(vehicle)
    if not plate then return false end
    local done, answer = Bridge.call('keys', give, src, vehicle, plate)
    return done and answer ~= false
end

---@param src integer
---@param vehicle integer
---@param plate string?
---@return boolean taken
function Bridge.removeKeys(src, vehicle, plate)
    if not DoesEntityExist(vehicle) then return false end -- before its plate: natives of the server raise an error for a vehicle that is gone
    plate = plate or plateOf(vehicle)
    if not plate then return false end
    local done, answer = Bridge.call('keys', remove, src, vehicle, plate)
    return done and answer ~= false
end

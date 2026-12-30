-- What was done to a vehicle, kept under its number plate in a table of its own. So it comes back whichever garage script brings the vehicle out,
-- also the things most garage scripts forget: stance, extras, neon.
Garage = {}

local ready = false

MySQL.ready(function()
    MySQL.query.await('CREATE TABLE IF NOT EXISTS {{ident}}_work (plate VARCHAR(12) NOT NULL PRIMARY KEY, work LONGTEXT NOT NULL)')
    ready = true
end)

---@param vehicle integer
---@return string
function Garage.plate(vehicle) return ((GetVehicleNumberPlateText(vehicle) or ''):gsub('^%s+', ''):gsub('%s+$', '')) end

---@param vehicle integer
---@param plate string
---@return boolean
function Garage.owned(vehicle, plate)
    if plate == '' then return false end -- it came into the game this moment
    if not Config.OnlyOwned then return true end
--@if framework=own
    return exports['{{core}}']:getVehicleId(vehicle) ~= nil
--@end
--@if framework=esx
    return MySQL.scalar.await('SELECT 1 FROM owned_vehicles WHERE TRIM(plate) = ?', { plate }) ~= nil
--@end
--@if framework=qbox,qbcore
    return MySQL.scalar.await('SELECT 1 FROM player_vehicles WHERE TRIM(plate) = ?', { plate }) ~= nil
--@end
--@if framework=ox
    return MySQL.scalar.await('SELECT 1 FROM vehicles WHERE TRIM(plate) = ?', { plate }) ~= nil
--@end
end

---@param plate string
---@return Change work everything that was done to this vehicle
function Garage.work(plate)
    if not ready then error('the table {{ident}}_work is not there yet') end
    local saved = MySQL.scalar.await('SELECT work FROM {{ident}}_work WHERE plate = ?', { plate })
    local work = saved and json.decode(saved) or {}
    return { props = work.props or {}, stance = work.stance or {} }
end

---Adds a change to what is there already.
---@param work Change
---@param change Change
---@return boolean new false when the vehicle has all of it
function Garage.merge(work, change)
    local new = false
    local function put(into, key, value)
        if json.encode(into[key]) ~= json.encode(value) then into[key], new = value, true end
    end
    for key, value in pairs(change.props) do
        if key == 'extras' then
            work.props.extras = work.props.extras or {}
            for number, off in pairs(value) do put(work.props.extras, number, off) end
        else
            put(work.props, key, value)
        end
    end
    for key, value in pairs(change.stance or {}) do put(work.stance, key, value) end
    return new
end

---@param plate string
---@param work Change
function Garage.save(plate, work)
    MySQL.update.await('INSERT INTO {{ident}}_work (plate, work) VALUES (?, ?) ON DUPLICATE KEY UPDATE work = VALUES(work)', { plate, json.encode(work) })
end

---Shows the work on the vehicle: ox_lib sets the parts through the driver's game, every game sets the stance for itself.
---@param vehicle integer
---@param work Change
function Garage.show(vehicle, work)
    local state = Entity(vehicle).state
    if next(work.props) then state:set('ox_lib:setVehicleProperties', work.props, true) end
    if work.stance and next(work.stance) then state:set('{{ident}}_stance', work.stance, true) end
end

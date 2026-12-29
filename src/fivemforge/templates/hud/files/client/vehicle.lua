-- What the speedometer shows.
Vehicle = {}

local MOTORCYCLE, BICYCLE, BOAT = 8, 13, 14 -- vehicle classes
local KMH, MPH = 3.6, 2.236936

---@param vehicle integer
---@return integer speed
---@return 'km/h'|'mph' unit
function Vehicle.speed(vehicle)
    local unit = Page.settings.unit
    local metric = unit == 'kmh' or unit ~= 'mph' and ShouldUseMetricMeasurements()
    return math.floor(GetEntitySpeed(vehicle) * (metric and KMH or MPH) + 0.5), metric and 'km/h' or 'mph'
end

---@param vehicle integer
---@return string|false gear R, 1 and up; false when it has none
function Vehicle.gear(vehicle)
    if GetVehicleClass(vehicle) == BICYCLE then return false end
    local gear = GetVehicleCurrentGear(vehicle)
    return gear == 0 and 'R' or tostring(gear)
end

---@param vehicle integer
---@return integer percent in steps of five: every step is one message
function Vehicle.rpm(vehicle)
    if not GetIsVehicleEngineRunning(vehicle) then return 0 end
    return math.floor(GetVehicleCurrentRpm(vehicle) * 20 + 0.5) * 5
end

---@param vehicle integer
---@return integer|false percent
function Vehicle.fuel(vehicle)
    if GetVehicleClass(vehicle) == BICYCLE then return false end
    return math.floor(math.min(math.max(Config.Fuel(vehicle), 0.0), 100.0) + 0.5)
end

---@param vehicle integer
---@return boolean only when a belt script says so: exports['{{name}}']:set('belt', false)
function Vehicle.unbelted(vehicle)
    local class = GetVehicleClass(vehicle)
    return Person.belt == false and class ~= BICYCLE and class ~= MOTORCYCLE and class ~= BOAT
end

---@param vehicle integer
---@return boolean
function Vehicle.broken(vehicle)
    return GetVehicleClass(vehicle) ~= BICYCLE and GetVehicleEngineHealth(vehicle) < 400.0
end

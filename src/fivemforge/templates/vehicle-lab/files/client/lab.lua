-- Results are printed in F8. Handling changed here counts for this vehicle on this client, until the vehicle is gone.
local KMH <const>, G <const> = 3.6, 9.81
local MARKS <const> = { 50, 100, 150, 200, 250, 300 }
local FIELDS <const> = {
    'fMass', 'fInitialDragCoeff', 'fDriveBiasFront', 'nInitialDriveGears', 'fInitialDriveForce', 'fInitialDriveMaxFlatVel',
    'fBrakeForce', 'fBrakeBiasFront', 'fHandBrakeForce', 'fSteeringLock', 'fTractionCurveMax', 'fTractionCurveMin', 'fTractionCurveLateral',
    'fTractionBiasFront', 'fLowSpeedTractionLossMult', 'fTractionLossMult', 'fSuspensionForce', 'fSuspensionCompDamp', 'fSuspensionReboundDamp',
    'fSuspensionRaise', 'fAntiRollBarForce', 'fAntiRollBarBiasFront',
}
local running = false
local tuned = { vehicle = 0, was = {}, now = {} }

local function say(text, ...) print(text:format(...)) end

---@return boolean go on measuring
local function active(vehicle) return running and DoesEntityExist(vehicle) end

local function speedOf(vehicle) return GetEntitySpeed(vehicle) * KMH end

-- ---- measuring -----------------------------------------------------------------------------------------------------

local function accel(vehicle)
    say('Full throttle from standstill, on a long straight road.')
    while active(vehicle) and speedOf(vehicle) > 1.0 do Wait(0) end
    while active(vehicle) and speedOf(vehicle) < 1.0 do Wait(0) end
    if not active(vehicle) then return end
    local start, last = GetGameTimer(), GetEntityCoords(vehicle)
    local distance, top, topAt, mark, quarter = 0.0, 0.0, start, 1, false
    while active(vehicle) do
        Wait(0)
        local now, pos, speed = GetGameTimer(), GetEntityCoords(vehicle), speedOf(vehicle)
        distance, last = distance + #(pos - last), pos
        while MARKS[mark] and speed >= MARKS[mark] do
            say('0-%d km/h  %.2f s  %.0f m', MARKS[mark], (now - start) / 1000, distance)
            mark = mark + 1
        end
        if not quarter and distance >= 402.3 then
            quarter = true
            say('402 m  %.2f s  at %.1f km/h', (now - start) / 1000, speed)
        end
        if speed > top + 0.2 then top, topAt = speed, now end
        if now - topAt > 4000 then break end
    end
    say('top speed %.1f km/h after %.0f m', top, distance)
end

local function brake(vehicle)
    say('Go above 105 km/h, then brake fully.')
    while active(vehicle) and speedOf(vehicle) < 105 do Wait(0) end
    while active(vehicle) and speedOf(vehicle) > 100 do Wait(0) end
    if not active(vehicle) then return end
    local start, distance, last = GetGameTimer(), 0.0, GetEntityCoords(vehicle)
    while active(vehicle) and speedOf(vehicle) > 1.0 do
        Wait(0)
        local pos = GetEntityCoords(vehicle)
        distance, last = distance + #(pos - last), pos
    end
    if not active(vehicle) then return end
    local seconds = (GetGameTimer() - start) / 1000
    say('100-0 km/h  %.1f m  %.2f s  mean %.2f g', distance, seconds, 100 / KMH / seconds / G)
end

local function grip(vehicle)
    say('Hold the tightest circle the car can take for 10 seconds.')
    Wait(2000)
    local peak, sum, count, stop = 0.0, 0.0, 0, GetGameTimer() + 8000
    local before, at = GetEntityVelocity(vehicle), GetGameTimer()
    while active(vehicle) and GetGameTimer() < stop do
        Wait(250)
        local now, time = GetEntityVelocity(vehicle), GetGameTimer()
        local seconds, speed = (time - at) / 1000, #vector2(now.x, now.y)
        if speed > 3 and seconds > 0 then
            local ax, ay = (now.x - before.x) / seconds, (now.y - before.y) / seconds
            local lateral = math.abs(ax * now.y - ay * now.x) / speed / G
            peak, sum, count = math.max(peak, lateral), sum + lateral, count + 1
        end
        before, at = now, time
    end
    if count > 0 then say('sideways  mean %.2f g  peak %.2f g', sum / count, peak) end
end

-- ---- handling ----------------------------------------------------------------------------------------------------------

---@param name string field, or Class.field for sub handling, for example CCarHandlingData.fCamberFront
---@return string class, string field, string? axis
local function split(name)
    local class, field = name:match('^(C%w+HandlingData)%.(.+)$')
    field = field or name
    local vector, axis = field:match('^(vec%w+)%.([xyz])$')
    return class or 'CHandlingData', vector or field, axis
end

---@return boolean the field is of a kind this script can write
local function writable(name)
    local _, field, axis = split(name)
    return axis ~= nil or field:find('^[fn]%u%w+$') ~= nil or field:find('^str%w+Flags$') ~= nil
end

local function read(vehicle, name)
    local class, field, axis = split(name)
    if axis then return GetVehicleHandlingVector(vehicle, class, field)[axis] end
    if field:sub(1, 1) == 'f' then return GetVehicleHandlingFloat(vehicle, class, field) end
    return GetVehicleHandlingInt(vehicle, class, field)
end

local function write(vehicle, name, value)
    local class, field, axis = split(name)
    if axis then
        local old = GetVehicleHandlingVector(vehicle, class, field)
        local new = { x = old.x, y = old.y, z = old.z }
        new[axis] = value + 0.0
        SetVehicleHandlingVector(vehicle, class, field, vector3(new.x, new.y, new.z))
    elseif field:sub(1, 1) == 'f' then
        SetVehicleHandlingFloat(vehicle, class, field, value + 0.0)
    else
        SetVehicleHandlingInt(vehicle, class, field, math.floor(value))
    end
end

--- The game takes new engine values over with this call. The number is per cent on top of the top speed: 0.0 adds nothing.
--- (From the documentation of the native, not seen in the game: if a new drive force changes nothing, try 1.0.)
local function refresh(vehicle) ModifyVehicleTopSpeed(vehicle, 0.0) end

---@param text string 1.5, *1.1, or for flags hexadecimal as in handling.meta
local function number(name, text, now)
    if name:find('Flags$') then return tonumber(text, 16) end
    local factor = text:match('^%*(.+)$')
    if factor then
        local by = tonumber(factor)
        return by and now * by
    end
    return tonumber(text)
end

local function set(vehicle, args)
    local name, text = args[2], args[3]
    if name and not text then name, text = name:match('^([%w.]+)=(.+)$') end
    if not name or not writable(name) then
        say('set <field> <value>, for example: set fBrakeForce 1.1, set fMass *1.2, set vecCentreOfMassOffset.z -0.1')
        return
    end
    local now = read(vehicle, name)
    local value = number(name, text, now)
    if not value then
        say('%s is not a number', text)
        return
    end
    if tuned.vehicle ~= vehicle then tuned = { vehicle = vehicle, was = {}, now = {} } end
    if tuned.was[name] == nil then tuned.was[name] = now end
    write(vehicle, name, value)
    refresh(vehicle)
    tuned.now[name] = read(vehicle, name)
    say('%s  %s -> %s', name, now, tuned.now[name])
end

local function reset(vehicle)
    if tuned.vehicle ~= vehicle then return end
    for name, value in pairs(tuned.was) do write(vehicle, name, value) end
    refresh(vehicle)
    tuned = { vehicle = 0, was = {}, now = {} }
    say('handling is back to what the file says')
end

--- The changes as a command for the forge, which writes them into handling.meta.
local function save(vehicle)
    local parts = {}
    for name, value in pairs(tuned.vehicle == vehicle and tuned.now or {}) do
        local _, field, axis = split(name)
        local text = field:find('Flags$') and ('%X'):format(value & 0xFFFFFFFF) or ('%.6g'):format(value)
        parts[#parts + 1] = ('--set %s%s=%s'):format(field, axis and '.' .. axis or '', text)
    end
    if #parts == 0 then
        say('nothing was changed with set')
        return
    end
    table.sort(parts)
    say('fivemforge vehicle handling <resource> %s', table.concat(parts, ' '))
end

local function dump(vehicle, args)
    local model = GetEntityModel(vehicle)
    say('%s: the game estimates %.1f km/h', GetDisplayNameFromVehicleModel(model), GetVehicleModelEstimatedMaxSpeed(model) * KMH)
    for _, field in ipairs(FIELDS) do
        if not args[2] or field:lower():find(args[2]:lower(), 1, true) then say('%s = %.6g', field, read(vehicle, field)) end
    end
end

-- ---- commands ------------------------------------------------------------------------------------------------------------

local MEASURE <const> = { accel = accel, brake = brake, grip = grip }
local CHANGE <const> = { set = set, reset = reset, save = save, dump = dump }

RegisterNetEvent('{{name}}:run', function(args)
    local action, vehicle = args[1] or 'help', GetVehiclePedIsIn(PlayerPedId(), false)
    if not MEASURE[action] and not CHANGE[action] then
        say('/{{ident}} car <model> [bike|boat|heli|plane|submarine|trailer], accel, brake, grip, dump [word], set <field> <value>, reset, save')
        return
    end
    if vehicle == 0 then
        say('sit in a vehicle first: /{{ident}} car sultan')
        return
    end
    if CHANGE[action] then
        CHANGE[action](vehicle, args)
        return
    end
    if running then
        running = false
        say('stopped')
        return
    end
    running = true
    MEASURE[action](vehicle)
    running = false
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() and tuned.vehicle ~= 0 and DoesEntityExist(tuned.vehicle) then reset(tuned.vehicle) end
end)

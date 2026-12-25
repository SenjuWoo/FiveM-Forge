-- Handling changed at run time belongs to one vehicle on one client: every client that sees the car applies its mode.
local KEY <const> = '{{name}}:drivemode'
local own = {} ---@type table<integer, table<string, number|vector3>> vehicle -> the values it had before

local KINDS <const> = { -- by the first letter of the field
    f = { GetVehicleHandlingFloat, SetVehicleHandlingFloat, function(value) return value + 0.0 end },
    n = { GetVehicleHandlingInt, SetVehicleHandlingInt, math.floor },
    s = { GetVehicleHandlingInt, SetVehicleHandlingInt, math.floor }, -- flags
    v = { GetVehicleHandlingVector, SetVehicleHandlingVector, function(value) return value end },
}

---@param name string field, or class.field
local function split(name)
    local class, field = name:match('^(%w+)%.(%w+)$')
    field = field or name
    return class or 'CHandlingData', field, KINDS[field:sub(1, 1)]
end

local function write(vehicle, name, value)
    local class, field, kind = split(name)
    kind[2](vehicle, class, field, kind[3](value))
end

---@param vehicle integer
---@param mode string? nil: back to its own values
local function apply(vehicle, mode)
    for name, value in pairs(own[vehicle] or {}) do write(vehicle, name, value) end
    own[vehicle] = nil
    if HandlingModes[mode] then
        local kept = {}
        for name, value in pairs(HandlingModes[mode].fields) do
            local class, field, kind = split(name)
            kept[name] = kind[1](vehicle, class, field)
            write(vehicle, name, type(value) == 'function' and value(kept[name]) or value)
        end
        own[vehicle] = kept
    end
    ModifyVehicleTopSpeed(vehicle, 0.0) -- per cent on top; the call makes the game take over new engine values
end

for _, vehicle in ipairs(GetGamePool('CVehicle')) do -- those that were in a mode before this script ran
    local mode = Entity(vehicle).state[KEY]
    if mode then apply(vehicle, mode) end
end

AddStateBagChangeHandler(KEY, '', function(bag, _, mode)
    local vehicle, stop = GetEntityFromStateBagName(bag), GetGameTimer() + 5000
    while vehicle == 0 and GetGameTimer() < stop do -- a car that comes into sight: its state can be here first
        Wait(50)
        vehicle = GetEntityFromStateBagName(bag)
    end
    for known in pairs(own) do
        if not DoesEntityExist(known) then own[known] = nil end
    end
    if vehicle ~= 0 then apply(vehicle, mode) end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for vehicle in pairs(own) do
        if DoesEntityExist(vehicle) then apply(vehicle, nil) end
    end
end)

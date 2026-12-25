-- The server says which car is in which mode. Clients know the numbers of a mode, so nobody can send his own.
local KEY <const> = '{{name}}:drivemode'

HandlingMode = {}

local active = {} ---@type table<integer, integer> vehicle -> the ped that drives it
local watching = false

local function watch()
    if watching then return end
    watching = true
    CreateThread(function()
        while next(active) do
            Wait(500)
            for vehicle, driver in pairs(active) do
                if not DoesEntityExist(vehicle) then
                    active[vehicle] = nil
                elseif GetPedInVehicleSeat(vehicle, -1) ~= driver then
                    HandlingMode.set(vehicle, nil)
                end
            end
        end
        watching = false
    end)
end

---@param vehicle integer somebody drives it
---@param mode string? a name from HandlingModes; nil is back to normal
---@return boolean
function HandlingMode.set(vehicle, mode)
    if not DoesEntityExist(vehicle) then return false end
    local driver = GetPedInVehicleSeat(vehicle, -1)
    if mode and (driver == 0 or not HandlingModes[mode] or not HandlingModes[mode].kinds[GetVehicleType(vehicle)]) then return false end
    local state = Entity(vehicle).state
    if state[KEY] ~= mode then state:set(KEY, mode, true) end
    active[vehicle] = mode and driver or nil
    watch()
    return true
end

RegisterCommand('drivemode', function(src, args)
    local ped = GetPlayerPed(src)
    local vehicle = ped ~= 0 and GetVehiclePedIsIn(ped, false) or 0
    if vehicle ~= 0 and GetPedInVehicleSeat(vehicle, -1) == ped then HandlingMode.set(vehicle, args[1]) end
end, false)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for vehicle in pairs(active) do
        if DoesEntityExist(vehicle) then Entity(vehicle).state:set(KEY, nil, true) end
    end
end)

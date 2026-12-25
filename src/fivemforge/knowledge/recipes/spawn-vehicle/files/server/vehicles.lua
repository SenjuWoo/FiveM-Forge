-- Vehicles made by the server: every player sees them, and they also work when clients may not create entities.
--   local vehicle, plate = Vehicles.spawn('sultan', vector4(...), { driver = src })
--   Vehicles.remove(vehicle)
Vehicles = {}

local EMPTY_MINUTES <const> = 15 -- a vehicle nobody sat in for this long is removed
local PLATE <const> = 'RENT' -- up to four letters, followed by four digits

local spawned = {} ---@type table<integer, { plate: string, emptySince: integer }>

---@return string
local function newPlate()
    local used = {}
    for _, info in pairs(spawned) do used[info.plate] = true end -- not read from the vehicle: a client writes the plate a moment later
    local plate
    repeat plate = ('%s%04d'):format(PLATE, math.random(0, 9999)) until not used[plate]
    return plate
end

---@class SpawnOptions
---@field driver integer? player who sits at the wheel right away
---@field plate string? 8 characters at most
---@field bucket integer? routing bucket
---@field type 'automobile'|'bike'|'boat'|'heli'|'plane'|'submarine'|'trailer'|'train'|nil default 'automobile'; it must fit the model

---Waits until the vehicle exists. Returns nil when that does not happen, for example with a wrong model name.
---@param model string
---@param coords vector4
---@param options SpawnOptions?
---@return integer? vehicle
---@return string? plate
function Vehicles.spawn(model, coords, options)
    options = options or {}
    local vehicle = CreateVehicleServerSetter(joaat(model), options.type or 'automobile', coords.x, coords.y, coords.z, coords.w)
    local limit = GetGameTimer() + 5000
    while not DoesEntityExist(vehicle) do
        if GetGameTimer() > limit then return nil end
        Wait(50)
    end

    local plate = options.plate or newPlate()
    spawned[vehicle] = { plate = plate, emptySince = GetGameTimer() }
    SetVehicleNumberPlateText(vehicle, plate)
    if options.bucket then SetEntityRoutingBucket(vehicle, options.bucket) end
    if options.driver and GetPlayerPed(options.driver) ~= 0 then
        SetPedIntoVehicle(GetPlayerPed(options.driver), vehicle, -1)
--@if keys=qb-vehiclekeys
        exports['qb-vehiclekeys']:GiveKeys(options.driver, plate)
--@else if keys=qbx_vehiclekeys
        exports.qbx_vehiclekeys:GiveKeys(options.driver, vehicle)
--@end
    end
    return vehicle, plate
end

---@param vehicle integer
function Vehicles.remove(vehicle)
    if not spawned[vehicle] then return end
    spawned[vehicle] = nil
    if DoesEntityExist(vehicle) then DeleteEntity(vehicle) end
end

---@param vehicle integer
---@return boolean
local function isEmpty(vehicle)
    for seat = -1, 6 do
        if GetPedInVehicleSeat(vehicle, seat) ~= 0 then return false end
    end
    return true
end

CreateThread(function()
    while true do
        Wait(60000)
        local now = GetGameTimer()
        for vehicle, info in pairs(spawned) do
            if not DoesEntityExist(vehicle) then
                spawned[vehicle] = nil
            elseif not isEmpty(vehicle) then
                info.emptySince = now
            elseif now - info.emptySince > EMPTY_MINUTES * 60000 then
                Vehicles.remove(vehicle)
            end
        end
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for vehicle in pairs(spawned) do
        if DoesEntityExist(vehicle) then DeleteEntity(vehicle) end
    end
end)

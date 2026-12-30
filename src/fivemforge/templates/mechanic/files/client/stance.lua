-- Height, track and camber of the wheels. The game forgets them in every frame and never sends them to others, so the server writes them on the
-- vehicle (state bag) and every client sets them for the vehicles near it.
Stance = {}

local BAG <const> = '{{ident}}_stance'
local NEAR <const> = 60.0
local all = {} ---@type table<integer, table<string, number>>
local standing = {} ---@type table<integer, table<integer, { track: number, camber: number, front: boolean, side: integer }>> wheels as they were
local near = {} ---@type table<integer, true>
local running = false

---@param vehicle integer
---@return table<integer, { track: number, camber: number, front: boolean, side: integer }>
local function wheelsOf(vehicle)
    local wheels = {}
    for wheel = 0, GetVehicleNumberOfWheels(vehicle) - 1 do
        local track = GetVehicleWheelXOffset(vehicle, wheel)
        wheels[wheel] = {
            track = track,
            camber = GetVehicleWheelYRotation(vehicle, wheel),
            front = wheel < 2, -- the first two are the front axle
            side = track < 0.0 and -1 or 1, -- left wheels stand at negative places
        }
    end
    return wheels
end

---@param vehicle integer
---@param stance table<string, number>
local function apply(vehicle, stance)
    for wheel, was in pairs(standing[vehicle]) do
        local track = stance[was.front and 'trackFront' or 'trackRear'] or 0.0
        local camber = stance[was.front and 'camberFront' or 'camberRear'] or 0.0
        SetVehicleWheelXOffset(vehicle, wheel, was.track + was.side * track)
        SetVehicleWheelYRotation(vehicle, wheel, was.camber - was.side * camber)
    end
end

---The loop runs only while a vehicle with a changed stance is near.
local function run()
    if running then return end

    running = true
    CreateThread(function()
        while next(near) do
            for vehicle in pairs(near) do
                if DoesEntityExist(vehicle) then apply(vehicle, all[vehicle]) else near[vehicle] = nil end
            end
            Wait(0)
        end
        running = false
    end)
end

---@param vehicle integer
---@param stance table<string, number>? nil: as it was built
function Stance.set(vehicle, stance)
    if not standing[vehicle] then
        if not stance then return end
        standing[vehicle] = wheelsOf(vehicle)
    end
    SetVehicleSuspensionHeight(vehicle, stance and stance.height or 0.0)
    all[vehicle] = stance or {}
    near[vehicle] = true
    run()
end

---What the server wrote on the vehicle.
---@param vehicle integer
---@return table<string, number>?
function Stance.of(vehicle) return Entity(vehicle).state[BAG] end

AddStateBagChangeHandler(BAG, '', function(bag, _, value)
    local vehicle = GetEntityFromStateBagName(bag)
    local tries = 0
    while vehicle == 0 and tries < 20 do -- the bag can arrive before the vehicle
        Wait(100)
        vehicle, tries = GetEntityFromStateBagName(bag), tries + 1
    end
    if vehicle ~= 0 then Stance.set(vehicle, value) end
end)

CreateThread(function()
    for _, vehicle in ipairs(GetGamePool('CVehicle')) do -- vehicles that were there before this script
        local stance = Stance.of(vehicle)
        if stance then Stance.set(vehicle, stance) end
    end
    while true do
        Wait(1000)
        local here = GetEntityCoords(cache.ped)
        for vehicle in pairs(all) do
            if not DoesEntityExist(vehicle) then
                all[vehicle], standing[vehicle], near[vehicle] = nil, nil, nil
            else
                near[vehicle] = #(GetEntityCoords(vehicle) - here) < NEAR or nil
            end
        end
        if next(near) then run() end
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= cache.resource then return end
    for vehicle in pairs(all) do
        if DoesEntityExist(vehicle) then
            apply(vehicle, {})
            SetVehicleSuspensionHeight(vehicle, 0.0)
        end
    end
end)

-- A test drive happens in a routing bucket of its own: nobody can steal the vehicle, and it cannot be used against others.
TestDrive = {}

local FIRST_BUCKET <const> = 7000 -- plus the player id
local drives = {} ---@type table<integer, { vehicle: integer, bucket: integer, back: vector3 }>
local nextAt = {} ---@type table<integer, integer> by player, in game time

---@param src integer
local function finish(src)
    local drive = drives[src]
    if not drive then return end

    drives[src] = nil
    if DoesEntityExist(drive.vehicle) then DeleteEntity(drive.vehicle) end
    local ped = GetPlayerPed(src)
    if ped == 0 then return end

    SetPlayerRoutingBucket(src, drive.bucket)
    SetEntityCoords(ped, drive.back.x, drive.back.y, drive.back.z - 1.0, false, false, false, false)
    TriggerClientEvent('{{name}}:testDriveOver', src)
end

---@param src integer
---@return boolean
function TestDrive.running(src)
    return drives[src] ~= nil
end

---@param src integer
---@param model string
---@param colour integer
---@param place vector4
---@param back vector3 where the player stands afterwards
---@return 'test_drive'|'test_pause'|'refused' result a key in locales/
function TestDrive.start(src, model, colour, place, back)
    if GetGameTimer() < (nextAt[src] or 0) then return 'test_pause' end

    local bucket, before = FIRST_BUCKET + src, GetPlayerRoutingBucket(src)
    SetRoutingBucketPopulationEnabled(bucket, false)
    local props = { color1 = colour, color2 = colour, plate = 'TEST' .. src }
    local vehicle = Vehicles.spawn(src, model, Vehicles.typeOf(src, model), place, props, bucket)
    if not vehicle then return 'refused' end

    drives[src] = { vehicle = vehicle, bucket = before, back = back }
    local endAt = GetGameTimer() + Config.TestDrive.seconds * 1000
    nextAt[src] = endAt + Config.TestDrive.pause * 1000
    CreateThread(function()
        while drives[src] and drives[src].vehicle == vehicle do
            Wait(500)
            local over = GetGameTimer() >= endAt or not DoesEntityExist(vehicle)
            if over or GetVehiclePedIsIn(GetPlayerPed(src), false) ~= vehicle then finish(src) end
        end
    end)
    return 'test_drive'
end

-- The driver has seen enough.
RegisterNetEvent('{{name}}:endTestDrive', function()
    finish(source)
end)

AddEventHandler('playerDropped', function()
    finish(source)
    nextAt[source] = nil
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for src in pairs(drives) do finish(src) end
end)

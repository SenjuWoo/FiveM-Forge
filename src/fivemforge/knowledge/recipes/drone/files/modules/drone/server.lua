-- The server makes the drone, so everybody sees it; the pilot moves it, and the server takes it away when it is somewhere it cannot be.
local config <const> = Config.Drone
local flying = {} ---@type table<integer, { drone: integer?, till: integer }>
local again = {} ---@type table<integer, integer>

---@param src integer
local function land(src)
    local mine = flying[src]
    if not mine then return end
    flying[src] = nil
    again[src] = os.time() + config.pause
    if mine.drone and DoesEntityExist(mine.drone) then DeleteEntity(mine.drone) end
    TriggerClientEvent('{{name}}:drone', src, false)
end

---@param src integer
local function start(src)
    if flying[src] then return land(src) end
    if not Framework.charId(src) or os.time() < (again[src] or 0) then return end
    if config.item and Framework.itemCount(src, config.item) < 1 then
        return TriggerClientEvent('ox_lib:notify', src, { description = locale('drone_need', (config.item:gsub('_', ' '))), type = 'error' })
    end
    local ok, why = Can.check(src, config.needs)
    local ped = GetPlayerPed(src)
    if ok and (GetVehiclePedIsIn(ped, false) ~= 0 or GetEntityHealth(ped) <= 0) then ok, why = false, locale('drone_not_here') end
    if not ok then return TriggerClientEvent('ox_lib:notify', src, { description = why, type = 'error' }) end

    local mine = { till = os.time() + config.battery + 5 }
    flying[src] = mine
    local at = GetEntityCoords(ped)
    local drone = CreateObjectNoOffset(joaat(config.model), at.x, at.y, at.z + 1.5, true, true, false)
    local till = GetGameTimer() + 5000
    while not DoesEntityExist(drone) and GetGameTimer() < till do Wait(50) end
    if not DoesEntityExist(drone) then
        flying[src] = nil
        return
    end
    if flying[src] ~= mine then return DeleteEntity(drone) end
    SetEntityRoutingBucket(drone, GetPlayerRoutingBucket(src))
    mine.drone = drone
    TriggerClientEvent('{{name}}:drone', src, NetworkGetNetworkIdFromEntity(drone))
end

RegisterNetEvent('{{name}}:droneStart', function()
    if Guard.allow(source, 'drone', 0.5, 2) then start(source) end
end)
RegisterNetEvent('{{name}}:droneLand', function() land(source) end)
if config.item then Framework.onUse(config.item, start) end
Framework.onLeave(land)

CreateThread(function()
    while true do
        Wait(2000)
        for src, mine in pairs(flying) do
            local gone = mine.drone and not DoesEntityExist(mine.drone)
            local far = mine.drone and not gone and #(GetEntityCoords(mine.drone) - GetEntityCoords(GetPlayerPed(src))) > config.range + 40.0
            if gone or far or os.time() > mine.till then land(src) end
        end
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, mine in pairs(flying) do
        if mine.drone and DoesEntityExist(mine.drone) then DeleteEntity(mine.drone) end
    end
end)

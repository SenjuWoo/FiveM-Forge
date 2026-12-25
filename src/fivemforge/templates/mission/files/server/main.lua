local NEAR <const> = 150.0 -- metres from the site at which truck and guards appear
local ARRIVED <const> = 8.0 -- metres around the drop-off
local TICK <const> = 1000

---@class Mission
---@field site integer
---@field step 'travel'|'take'|'return'
---@field endsAt integer game time
---@field truck integer?
---@field guards integer[]

local missions = {} ---@type table<integer, Mission> by player
local taken = {} ---@type table<integer, true> sites with a mission

---@param charId string
---@return integer minutes
local function cooldownLeft(charId)
    local last = GetResourceKvpInt('last:' .. charId)
    return math.max(0, math.ceil((last + Config.Cooldown * 60 - os.time()) / 60))
end

---@return integer?
local function freeSite()
    local free = {}
    for i in ipairs(Config.Sites) do
        if not taken[i] then free[#free + 1] = i end
    end
    return #free > 0 and free[math.random(#free)] or nil
end

---@param entity integer
---@return boolean
local function waitFor(entity)
    local limit = GetGameTimer() + 5000
    while not DoesEntityExist(entity) do
        if GetGameTimer() > limit then return false end
        Wait(50)
    end
    return true
end

---@param mission Mission
local function removeEntities(mission)
    for _, guard in ipairs(mission.guards) do
        if DoesEntityExist(guard) then DeleteEntity(guard) end
    end
    if mission.truck and DoesEntityExist(mission.truck) then DeleteEntity(mission.truck) end
end

---@param mission Mission
---@param src integer
---@return boolean
local function spawnSite(mission, src)
    local spot, guard = Config.Spots[mission.site], Config.Guard
    local bucket = GetPlayerRoutingBucket(src)
    mission.truck = CreateVehicleServerSetter(joaat(Config.Truck), 'automobile', spot.truck.x, spot.truck.y, spot.truck.z, spot.truck.w)
    if not waitFor(mission.truck) then return false end
    SetEntityRoutingBucket(mission.truck, bucket)

    for _, place in ipairs(spot.guards) do
        local ped = CreatePed(4, joaat(guard.model), place.x, place.y, place.z, place.w, true, true)
        if waitFor(ped) then
            mission.guards[#mission.guards + 1] = ped
            SetEntityRoutingBucket(ped, bucket)
            -- Orders sent now would be lost when nobody controls the ped yet: the client that does reads them from here.
            Entity(ped).state:set('{{ident}}_guard', { weapon = guard.weapon, accuracy = guard.accuracy }, true)
        end
    end
    return true
end

---@param src integer
---@param mission Mission
local function tellStep(src, mission)
    TriggerClientEvent('{{name}}:step', src, mission.step, mission.site, (mission.endsAt - GetGameTimer()) // 1000)
end

---@param src integer
---@param result 'done'|'time'|'dead'|'lost'|'cancelled'|'dropped'
---@param amount integer?
local function finish(src, result, amount)
    local mission = missions[src]
    if not mission then return end

    missions[src] = nil
    taken[mission.site] = nil
    removeEntities(mission)
    if result ~= 'dropped' then TriggerClientEvent('{{name}}:ended', src, result, amount) end
    TriggerEvent('{{name}}:finished', src, result, amount)
end

---@param src integer
---@param mission Mission
local function pay(src, mission)
    local health = math.max(0.0, math.min(1000.0, GetVehicleBodyHealth(mission.truck))) / 1000
    local amount = math.floor(Config.Reward.amount * (0.5 + health / 2))
    finish(src, 'done', amount) -- ended before the money: nothing can pay twice
    Framework.addMoney(src, Config.Reward.account, amount, '{{name}}')
end

---One look at the mission. The client is never asked how far it is.
---@param src integer
---@param mission Mission
local function advance(src, mission)
    local ped = GetPlayerPed(src)
    if GetGameTimer() > mission.endsAt then return finish(src, 'time') end
    if ped == 0 or GetEntityHealth(ped) <= 100 then return finish(src, 'dead') end -- 100 and less is dead or down

    if mission.step == 'travel' then
        if not Guard.near(src, Config.Sites[mission.site].coords, NEAR) then return end
        local ok = spawnSite(mission, src)
        if missions[src] ~= mission then return removeEntities(mission) end -- ended while the truck was being made
        if not ok then return finish(src, 'lost') end
        mission.step = 'take'
        return tellStep(src, mission)
    end

    if not DoesEntityExist(mission.truck) or GetVehicleEngineHealth(mission.truck) <= 0 then return finish(src, 'lost') end
    local driving = GetPedInVehicleSeat(mission.truck, -1) == ped
    if mission.step == 'take' and driving then
        mission.step = 'return'
        return tellStep(src, mission)
    end
    if mission.step == 'return' and driving and GetEntitySpeed(mission.truck) < 1.0
        and #(GetEntityCoords(mission.truck) - Config.DropOff) <= ARRIVED then
        pay(src, mission)
    end
end

---@param src integer
---@param mission Mission
local function run(src, mission)
    while missions[src] == mission do
        advance(src, mission)
        Wait(TICK)
    end
end

---@return boolean started
---@return string? message a key in locales/
---@return integer? value for the message
lib.callback.register('{{name}}:start', function(src)
    if not Guard.allow(src, 'start', 0.5, 2) then return false, 'slow_down' end
    if missions[src] then return false, 'running' end
    if not Guard.near(src, Config.Contact.coords.xyz, Config.Distance + 2.0) then return false, 'refused' end

    local charId = Framework.charId(src)
    if not charId then return false, 'refused' end
    local minutes = cooldownLeft(charId)
    if minutes > 0 then return false, 'cooldown', minutes end

    local site = freeSite()
    if not site or missions[src] then return false, 'no_work' end

    SetResourceKvpInt('last:' .. charId, os.time())
    taken[site] = true
    local mission = { site = site, step = 'travel', endsAt = GetGameTimer() + Config.Minutes * 60000, guards = {} }
    missions[src] = mission
    tellStep(src, mission)
    CreateThread(function() run(src, mission) end)
    return true
end)

RegisterNetEvent('{{name}}:cancel', function() finish(source, 'cancelled') end)
AddEventHandler('playerDropped', function() finish(source, 'dropped') end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, mission in pairs(missions) do removeEntities(mission) end
end)

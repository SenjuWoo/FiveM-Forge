local running = {} ---@type table<integer, string> player -> place

local GLOBAL_KEY <const> = 'last'

---Cooldowns are stored, so a restart of the script does not open every register again.
---@param key string
---@param minutes integer
---@return integer minutesLeft
local function cooldownLeft(key, minutes)
    local last = GetResourceKvpInt(key)
    return math.max(0, math.ceil((last + minutes * 60 - os.time()) / 60))
end

---@return integer[] players
local function policeOnDuty()
    local list = {}
    for _, id in ipairs(GetPlayers()) do
        local src = tonumber(id) --[[@as integer]]
        local job = Framework.job(src)
        if job and job.duty and Config.PoliceJobs[job.name] then list[#list + 1] = src end
    end
    return list
end

---@param src integer
---@return boolean
local function isAlive(src)
    local ped = GetPlayerPed(src)
    return ped ~= 0 and GetEntityHealth(ped) > 100 -- 100 and less is dead or down
end

---@param src integer
---@param placeId string
---@param reason 'left'|'dead'|'cancelled'|'dropped'
local function stop(src, placeId, reason)
    running[src] = nil
    TriggerEvent('{{name}}:stopped', src, placeId, reason)
    if reason ~= 'dropped' then TriggerClientEvent('{{name}}:ended', src, placeId) end
end

---Watches the robber every second and pays at the end. The client is never asked whether it is done.
---@param src integer
---@param placeId string
---@param place Place
local function watch(src, placeId, place)
    local finishAt = GetGameTimer() + place.seconds * 1000
    while running[src] == placeId do
        if not isAlive(src) then return stop(src, placeId, 'dead') end
        if not Guard.near(src, place.coords, Config.StayWithin) then return stop(src, placeId, 'left') end

        if GetGameTimer() >= finishAt then
            running[src] = nil
            local amount = math.random(Config.Reward.min, Config.Reward.max)
            Framework.addMoney(src, Config.Reward.account, amount, '{{name}}')
            TriggerClientEvent('{{name}}:ended', src, placeId, amount)
            TriggerEvent('{{name}}:finished', src, placeId, amount)
            return
        end
        Wait(1000)
    end
end

---@return boolean started
---@return string? message a key in locales/
---@return integer? value for the message
lib.callback.register('{{name}}:start', function(src, placeId)
    if not Guard.allow(src, 'start', 0.5, 2) then return false, 'slow_down' end

    local place = type(placeId) == 'string' and Config.Places[placeId]
    if not place or running[src] or not Framework.charId(src) or not isAlive(src) then return false, 'refused' end
    if not Guard.near(src, place.coords, Config.Distance + 2.0) then return false, 'refused' end
    if Config.NeedsWeapon and GetSelectedPedWeapon(GetPlayerPed(src)) == `WEAPON_UNARMED` then return false, 'needs_weapon' end

    local minutes = math.max(cooldownLeft(placeId, Config.PlaceCooldown), cooldownLeft(GLOBAL_KEY, Config.GlobalCooldown))
    if minutes > 0 then return false, 'cooldown', minutes end

    -- Taken before the framework is asked anything: two robbers cannot start at the same moment.
    local before, beforeAnywhere = GetResourceKvpInt(placeId), GetResourceKvpInt(GLOBAL_KEY)
    SetResourceKvpInt(placeId, os.time())
    SetResourceKvpInt(GLOBAL_KEY, os.time())

    local police = policeOnDuty()
    if #police < Config.MinPolice then
        SetResourceKvpInt(placeId, before)
        SetResourceKvpInt(GLOBAL_KEY, beforeAnywhere)
        return false, 'no_police'
    end

    running[src] = placeId
    for _, officer in ipairs(police) do TriggerClientEvent('{{name}}:alert', officer, placeId) end
    TriggerEvent('{{name}}:started', src, placeId, place.coords)
    CreateThread(function() watch(src, placeId, place) end)
    return true
end)

RegisterNetEvent('{{name}}:cancel', function()
    local src = source
    if running[src] then stop(src, running[src], 'cancelled') end
end)

AddEventHandler('playerDropped', function()
    local src = source
    if running[src] then stop(src, running[src], 'dropped') end
end)

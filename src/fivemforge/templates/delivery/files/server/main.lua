---@class Tour
---@field owner string the character who drives it
---@field van integer
---@field stops integer[] indexes into Config.Stops, in order
---@field at integer which of them is next
---@field from vector3 where the current leg began
---@field since integer game timer of that moment

local tours = {} ---@type table<integer, Tour>

---@param src integer
---@return boolean
local function mayWork(src)
    if not Framework.charId(src) then return false end
    if not Config.Job then return true end

    local job = Framework.job(src)
    return job ~= nil and job.name == Config.Job and job.duty
end

---@param src integer
---@return boolean
local function atDepot(src)
    return Guard.near(src, Config.Depot.coords.xyz, Config.Distance + 2.0)
end

---@param tour Tour
---@param coords vector3
---@return boolean
local function vanNear(tour, coords)
    return DoesEntityExist(tour.van) and #(GetEntityCoords(tour.van) - coords) <= Config.VanDistance
end

---@return integer[]
local function pickStops()
    local all, picked = {}, {}
    for i = 1, #Config.Stops do all[i] = i end
    for i = 1, math.min(Config.StopsPerTour, #all) do picked[i] = table.remove(all, math.random(#all)) end
    return picked
end

---@return integer? van
local function spawnVan()
    for _, spawn in ipairs(Config.Spawns) do
        if not lib.getClosestVehicle(spawn.xyz, 3.0) then
            local van = CreateVehicleServerSetter(Config.Vehicle.model, Config.Vehicle.type, spawn.x, spawn.y, spawn.z, spawn.w)
            local giveUpAt = GetGameTimer() + 5000
            while not DoesEntityExist(van) do
                if GetGameTimer() > giveUpAt then return nil end
                Wait(50)
            end
            return van
        end
    end
end

---The deposit is noted until the shift ends. When the player crashes or the script stops in between, the note stays
---and the money comes back at the next visit to the depot.
---@param owner string
---@return string
local function noteOf(owner) return 'deposit:' .. owner end

---@param src integer
---@param owner string
local function returnOldDeposit(src, owner)
    local note = noteOf(owner)
    local amount = GetResourceKvpInt(note)
    if amount == 0 then return end

    DeleteResourceKvp(note)
    Framework.addMoney(src, 'bank', amount, '{{name}} deposit back')
end

---Ends a tour and removes the van.
---@param src integer
local function endTour(src)
    local tour = tours[src]
    tours[src] = nil
    if tour and DoesEntityExist(tour.van) then DeleteEntity(tour.van) end
end

---@return string result a key in locales/
---@return integer? stop index into Config.Stops
---@return integer? van network id
lib.callback.register('{{name}}:start', function(src)
    if not Guard.allow(src, 'start', 0.5, 2) then return 'slow_down' end
    if tours[src] or not atDepot(src) then return 'refused' end
    if not mayWork(src) then return 'wrong_job' end

    local owner = Framework.charId(src) --[[@as string]]
    local _, result, stop, netId = Guard.exclusive('start:' .. src, function()
        returnOldDeposit(src, owner)
        if not Framework.removeMoney(src, 'bank', Config.Deposit, '{{name}} deposit') then return 'no_money' end

        SetResourceKvpInt(noteOf(owner), Config.Deposit)
        local van = spawnVan()
        if not van then
            returnOldDeposit(src, owner)
            return 'blocked'
        end
        if Framework.charId(src) ~= owner then -- left while the van was created
            DeleteEntity(van)
            return 'refused'
        end

        local stops = pickStops()
        tours[src] = { owner = owner, van = van, stops = stops, at = 1, from = Config.Depot.coords.xyz, since = GetGameTimer() }
        return 'started', stops[1], NetworkGetNetworkIdFromEntity(van)
    end)
    return result or 'slow_down', stop, netId
end)

---@return string result a key in locales/
---@return integer? stop the next one; nil after the last
---@return integer? pay
lib.callback.register('{{name}}:deliver', function(src)
    if not Guard.allow(src, 'deliver', 0.5, 2) then return 'slow_down' end

    local tour = tours[src]
    local coords = tour and tour.at <= #tour.stops and Config.Stops[tour.stops[tour.at]]
    if not coords or not Guard.near(src, coords, Config.Distance + 2.0) then return 'refused' end
    if GetVehiclePedIsIn(GetPlayerPed(src), false) ~= 0 then return 'refused' end
    if not vanNear(tour, coords) then return 'no_van' end

    local metres = #(coords - tour.from)
    if GetGameTimer() - tour.since < metres / Config.FastestSpeed * 1000 then
        TriggerEvent('{{name}}:suspicious', src, metres, GetGameTimer() - tour.since)
        return 'refused'
    end

    tour.at, tour.from, tour.since = tour.at + 1, coords, GetGameTimer()
    local pay = math.floor(Config.Pay.base + metres / 1000 * Config.Pay.perKilometre)
    Framework.addMoney(src, 'bank', pay, '{{name}}')
    TriggerEvent('{{name}}:delivered', src, pay)
    return tour.stops[tour.at] and 'delivered' or 'last_delivered', tour.stops[tour.at], pay
end)

---Ends the shift at the depot. The deposit comes back when the van does.
---@return string result a key in locales/
lib.callback.register('{{name}}:finish', function(src)
    if not Guard.allow(src, 'finish', 0.5, 2) then return 'slow_down' end

    local tour = tours[src]
    if not tour or not atDepot(src) then return 'refused' end

    local returned = vanNear(tour, Config.Depot.coords.xyz)
    endTour(src)
    if returned then returnOldDeposit(src, tour.owner) else DeleteResourceKvp(noteOf(tour.owner)) end
    return returned and 'finished' or 'van_lost'
end)

Framework.onLeave(endTour) -- also back to the character selection: the next character has no tour

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end

    for src in pairs(tours) do endTour(src) end
end)

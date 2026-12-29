---@class Deal
---@field ped integer the customer
---@field product { item: string, label: string }
---@field count integer
---@field pay integer
---@field readyAt integer game time from which the handover can be finished
---@field endsAt integer

local ANSWER_SECONDS <const> = 20 -- how long an offer stands

local deals = {} ---@type table<integer, Deal> by player
local asked = {} ---@type table<integer, true> people who were offered something, until they are gone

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

---The person a client points at, when it is one that can buy: a living pedestrian of the game right next to the player.
---@param src integer
---@param netId any
---@return integer?
local function customer(src, netId)
    netId = Guard.int(netId, 1, 65535)
    local ped = netId and NetworkGetEntityFromNetworkId(netId)
    if not ped or ped == 0 or not DoesEntityExist(ped) or GetEntityType(ped) ~= 1 then return nil end
    if IsPedAPlayer(ped) or GetEntityPopulationType(ped) == 7 then return nil end -- 7: made by a script, a shop keeper for example
    if GetEntityHealth(ped) <= 100 or GetVehiclePedIsIn(ped, false) ~= 0 then return nil end
    if GetEntityRoutingBucket(ped) ~= GetPlayerRoutingBucket(src) then return nil end
    return Guard.near(src, GetEntityCoords(ped), Config.Distance + 1.5, false) and ped or nil
end

---@param range integer[]
---@return integer
local function between(range)
    return math.random(range[1], range[2])
end

---@param src integer
---@return { item: string, label: string, count: integer[], price: integer[] }?
local function pickProduct(src)
    local carried = {}
    for _, product in ipairs(Config.Products) do
        if Framework.itemCount(src, product.item) > 0 then carried[#carried + 1] = product end
    end
    return #carried > 0 and carried[math.random(#carried)] or nil
end

---@param src integer
---@param police integer[]
local function callPolice(src, police)
    local coords = GetEntityCoords(GetPlayerPed(src))
    for _, officer in ipairs(police) do TriggerClientEvent('{{name}}:alert', officer, coords) end
    TriggerEvent('{{name}}:reported', src, coords)
end

---@return { label: string, count: integer, pay: integer }? offer nil when nothing comes of it
---@return string? message a key in locales/
lib.callback.register('{{name}}:offer', function(src, netId)
    if not Guard.allow(src, 'offer', 0.5, 2) then return nil, 'slow_down' end
    if deals[src] and GetGameTimer() < deals[src].endsAt then return nil, 'slow_down' end

    local ped = customer(src, netId)
    if not ped or not Framework.charId(src) then return nil, 'refused' end
    if asked[ped] then return nil, 'asked_before' end

    local product = pickProduct(src)
    if not product then return nil, 'nothing_to_sell' end

    local police = policeOnDuty()
    if #police < Config.MinPolice then return nil, 'nobody_buys' end
    if asked[ped] or not DoesEntityExist(ped) then return nil, 'asked_before' end -- the framework may have taken its time

    asked[ped] = true
    if math.random(100) <= Config.RefuseChance then
        if math.random(100) <= Config.CallChance then callPolice(src, police) end
        return nil, 'not_interested'
    end

    local count = math.min(between(product.count), Framework.itemCount(src, product.item))
    local bonus = math.min(#police * Config.PoliceBonus, Config.MaxBonus)
    local pay = count * between(product.price) * (100 + bonus) // 100
    local now = GetGameTimer()
    deals[src] = {
        ped = ped,
        product = product,
        count = count,
        pay = pay,
        readyAt = now + Config.DealSeconds * 1000 - 500, -- half a second for the way of the messages
        endsAt = now + (Config.DealSeconds + ANSWER_SECONDS) * 1000,
    }
    return { label = product.label, count = count, pay = pay }
end)

---The handover. What is sold and for how much was fixed with the offer; the client only says that it is done.
---@return integer? pay
---@return string? message a key in locales/
lib.callback.register('{{name}}:sell', function(src)
    local deal = deals[src]
    deals[src] = nil
    local now = GetGameTimer()
    if not deal or now < deal.readyAt or now > deal.endsAt then return nil, 'refused' end
    if not DoesEntityExist(deal.ped) or GetEntityHealth(deal.ped) <= 100 then return nil, 'refused' end
    if not Guard.near(src, GetEntityCoords(deal.ped), Config.Distance + 1.5, GetEntityRoutingBucket(deal.ped)) then return nil, 'too_far' end

    local item = deal.product.item
    if not Framework.removeItem(src, item, deal.count) then return nil, 'nothing_to_sell' end

    local paid
    if Config.PayAsItem then
        paid = Framework.addItem(src, Config.PayAsItem, deal.pay)
    else
        paid = Framework.addMoney(src, Config.Account, deal.pay, '{{name}}')
    end
    if not paid then
        Framework.addItem(src, item, deal.count)
        return nil, 'no_room'
    end

    TriggerEvent('{{name}}:sold', src, item, deal.count, deal.pay)
    return deal.pay
end)

AddEventHandler('entityRemoved', function(entity) asked[entity] = nil end) -- the number may come back for somebody else
AddEventHandler('playerDropped', function() deals[source] = nil end)

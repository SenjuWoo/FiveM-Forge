-- Peds that the server makes and gives orders to.
--   local ped = Peds.make(model, vector4(...), order, bucket?)    waits a moment; nil when the game could not make it
--   Peds.order(ped, order)     Peds.alive(ped)     Peds.remove(ped)
-- order = { kind = 'wander' }                                       animals and people who walk around
--         { kind = 'guard', weapon = 'WEAPON_PISTOL', accuracy = 30 }   attacks players who come near
--         { kind = 'follow', who = src, run = true }                 walks behind a player
--         { kind = 'stay', anim = { dict, clip } }                   stands there
--         { kind = 'hunt', weapon = 'WEAPON_BAT', accuracy = 20 }    attacks the nearest player, wherever he is
--           guard and hunt also take health = 800, for somebody who is hard to beat
--         { kind = 'enter', vehicle = netId, seat = 2 }              gets into a vehicle; { kind = 'leave' } gets out and walks away
-- Another kind: Orders.add('dance', function(ped, order) ... return true end) in a client script.
Peds = {}

local made = {} ---@type table<integer, true>
local serial = 0

---@param ped integer
---@param order table
function Peds.order(ped, order)
    if not DoesEntityExist(ped) then return end
    serial = serial + 1
    order.n = serial
    Entity(ped).state:set('{{ident}}_order', order, true)
end

---@param model string
---@param coords vector4
---@param order table?
---@param bucket integer?
---@return integer? ped
function Peds.make(model, coords, order, bucket)
    local ped = CreatePed(4, joaat(model), coords.x, coords.y, coords.z, coords.w, true, true)
    local till = GetGameTimer() + 5000
    while not DoesEntityExist(ped) do
        if GetGameTimer() > till then return nil end
        Wait(50)
    end
    made[ped] = true
    if bucket and bucket ~= 0 then SetEntityRoutingBucket(ped, bucket) end
    if order then Peds.order(ped, order) end
    return ped
end

---@param ped integer?
---@return boolean
function Peds.alive(ped) return ped ~= nil and DoesEntityExist(ped) and GetEntityHealth(ped) > 0 end

---@param ped integer?
function Peds.remove(ped)
    if not ped or not made[ped] then return end
    made[ped] = nil
    if DoesEntityExist(ped) then DeleteEntity(ped) end
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for ped in pairs(made) do
        if DoesEntityExist(ped) then DeleteEntity(ped) end
    end
end)

-- Networked things made by the server. These three natives need no client, so the thing exists when the call returns.
--   local entity, reason = Spawner.ped('s_m_y_cop_01', vector4(...))
--   local entity, reason = Spawner.object('prop_roadcone02a', vector4(...), src)      counts for this player
--   local entity, reason = Spawner.vehicle('sultan', 'automobile', vector4(...), src)
--   Spawner.remove(entity)
-- reason: 'player_limit', 'total_limit' or 'not_created'
Spawner = {}

local PER_PLAYER <const> = 5
local TOTAL <const> = 200

local made = {} ---@type table<integer, integer> entity -> the player it counts for, 0 for nobody

---@param src integer?
---@return integer total
---@return integer ofPlayer
local function count(src)
    local total, own = 0, 0
    for _, owner in pairs(made) do
        total = total + 1
        if owner == src then own = own + 1 end
    end
    return total, own
end

---@param src integer?
---@param bucket integer? default: the one the player is in, else the main world
---@param make fun(): integer
---@return integer? entity
---@return string? reason
local function create(src, bucket, make)
    local total, own = count(src)
    if total >= TOTAL then return nil, 'total_limit' end
    if src and own >= PER_PLAYER then return nil, 'player_limit' end

    local entity = make()
    if not DoesEntityExist(entity) then return nil, 'not_created' end

    made[entity] = src or 0
    bucket = bucket or src and GetPlayerRoutingBucket(src) or 0
    if bucket ~= 0 then SetEntityRoutingBucket(entity, bucket) end
    return entity
end

---@param model string
---@param at vector4
---@param src integer? player it counts for; it goes when the player leaves
---@param bucket integer?
function Spawner.ped(model, at, src, bucket)
    return create(src, bucket, function() return CreatePed(4, joaat(model), at.x, at.y, at.z, at.w, true, true) end)
end

---@param model string
---@param at vector4
---@param src integer?
---@param bucket integer?
function Spawner.object(model, at, src, bucket)
    local entity, reason = create(src, bucket, function() return CreateObjectNoOffset(joaat(model), at.x, at.y, at.z, true, true, false) end)
    if entity then SetEntityHeading(entity, at.w) end
    return entity, reason
end

---@param model string
---@param kind 'automobile'|'bike'|'boat'|'heli'|'plane'|'submarine'|'trailer'|'train' it must fit the model
---@param at vector4
---@param src integer?
---@param bucket integer?
function Spawner.vehicle(model, kind, at, src, bucket)
    return create(src, bucket, function() return CreateVehicleServerSetter(joaat(model), kind, at.x, at.y, at.z, at.w) end)
end

---@param entity integer
function Spawner.remove(entity)
    if not made[entity] then return end
    made[entity] = nil
    if DoesEntityExist(entity) then DeleteEntity(entity) end
end

AddEventHandler('entityRemoved', function(entity) made[entity] = nil end)

AddEventHandler('playerDropped', function()
    local src = source
    for entity, owner in pairs(made) do
        if owner == src then Spawner.remove(entity) end
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for entity in pairs(made) do Spawner.remove(entity) end
end)

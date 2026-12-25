-- Private copies of the world. Players who entered with the same key see each other and nobody else.
--   Instance.enter(src, 'apartment:42', vector4(...)) -> boolean
--   Instance.leave(src)                 back to where the player came from
--   Instance.of(src) -> string?         the key, nil outside
Instance = {}

local FIRST <const> = 5000 -- this resource uses the buckets from here on; change it when another one does too

---@type table<string, { bucket: integer, players: integer }>
local open = {}
---@type table<integer, { key: string, coords: vector3, heading: number, bucket: integer }> the way back of every player inside
local inside = {}

---@return integer
local function freeBucket()
    local used = {}
    for _, instance in pairs(open) do used[instance.bucket] = true end
    local bucket = FIRST
    while used[bucket] do bucket = bucket + 1 end
    return bucket
end

---@param src integer
local function forget(src)
    local place = inside[src]
    if not place then return end

    inside[src] = nil
    local instance = open[place.key]
    instance.players = instance.players - 1
    if instance.players == 0 then open[place.key] = nil end
end

---@param src integer
---@param coords vector3|vector4
---@param heading number
---@param bucket integer
local function send(src, coords, heading, bucket)
    local ped = GetPlayerPed(src)
    SetPlayerRoutingBucket(src, bucket)
    SetEntityCoords(ped, coords.x, coords.y, coords.z, false, false, false, false)
    SetEntityHeading(ped, heading)
end

---Refused in a vehicle: it would stay behind in the other world.
---@param src integer
---@param key string players with the same key meet
---@param coords vector4 where to stand inside
---@return boolean
function Instance.enter(src, key, coords)
    local ped = GetPlayerPed(src)
    if ped == 0 or GetVehiclePedIsIn(ped, false) ~= 0 then return false end

    local back = inside[src] -- from one instance into another: the way back stays the first one
    if back and back.key == key then return true end
    forget(src)

    local instance = open[key]
    if not instance then
        instance = { bucket = freeBucket(), players = 0 }
        open[key] = instance
        SetRoutingBucketPopulationEnabled(instance.bucket, false)
    end
    instance.players = instance.players + 1
    inside[src] = {
        key = key,
        coords = back and back.coords or GetEntityCoords(ped),
        heading = back and back.heading or GetEntityHeading(ped),
        bucket = back and back.bucket or GetPlayerRoutingBucket(src),
    }
    send(src, coords, coords.w, instance.bucket)
    return true
end

---@param src integer
---@return boolean
function Instance.leave(src)
    local place = inside[src]
    if not place then return false end

    forget(src)
    send(src, place.coords, place.heading, place.bucket)
    return true
end

---@param src integer
---@return string?
function Instance.of(src)
    return inside[src] and inside[src].key
end

AddEventHandler('playerDropped', function() forget(source) end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for src, place in pairs(inside) do send(src, place.coords, place.heading, place.bucket) end
end)

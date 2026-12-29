-- Checks for everything a client sends. A net event can arrive from any player at any time with any arguments.
Guard = {}

local buckets = {} ---@type table<integer, table<string, { tokens: number, at: integer }>>
local locks = {} ---@type table<string, true>

---A whole number from min to max, or nil. Strings, fractions, NaN and infinity are refused; 5.0 becomes 5.
---@param value any
---@param min integer
---@param max integer
---@return integer?
function Guard.int(value, min, max)
    if math.type(value) == 'float' then value = math.tointeger(value) end
    if math.type(value) ~= 'integer' or value < min or value > max then return nil end
    return value
end

---True when the player's character stands within `distance` metres of `coords`, as the server sees it.
---A player in a private copy of the world (routing bucket) stands at the same coordinates and is not there.
---@param src integer
---@param coords vector3
---@param distance number
---@param bucket integer|false|nil the copy the place is in: default the shared world, for a person or a vehicle its own, false for any
---@return boolean
function Guard.near(src, coords, distance, bucket)
    local ped = GetPlayerPed(src)
    if ped == 0 or #(GetEntityCoords(ped) - coords) > distance then return false end
    return bucket == false or GetPlayerRoutingBucket(src) == (bucket or 0)
end

---Rate limit: `perSecond` calls on average, `burst` at once. `key` is a constant of the script, never client text.
---@param src integer
---@param key string
---@param perSecond number
---@param burst integer
---@return boolean
function Guard.allow(src, key, perSecond, burst)
    local mine = buckets[src]
    if not mine then
        mine = {}
        buckets[src] = mine
    end

    local now = GetGameTimer()
    local bucket = mine[key] or { tokens = burst, at = now }
    mine[key] = bucket
    bucket.tokens = math.min(burst, bucket.tokens + (now - bucket.at) / 1000 * perSecond)
    bucket.at = now
    if bucket.tokens < 1 then return false end

    bucket.tokens = bucket.tokens - 1
    return true
end

---Runs fn alone: while it waits for a database or a framework, a second call with the same key is refused.
---@param key string
---@param fn fun(): ...
---@return boolean ran false when the key was busy or fn raised an error
---@return any ... what fn returned
function Guard.exclusive(key, fn)
    if locks[key] then return false end

    locks[key] = true
    local result = table.pack(pcall(fn))
    locks[key] = nil

    if not result[1] then
        print(('^1%s: %s^7'):format(key, result[2]))
        return false
    end
    return true, table.unpack(result, 2, result.n)
end

AddEventHandler('playerDropped', function()
    buckets[source] = nil
end)

-- Private copies of the world (routing buckets): a flat, a test drive, a race. Players in different copies do not see each other.
--   local bucket = Buckets.take('flat:42')      the same key gives the same copy
--   Buckets.free('flat:42')
-- Every resource with this file takes its numbers from one list, so two of them never hand out the same copy.
Buckets = {}

local LIST <const> = 'privateWorlds' -- a GlobalState key that stays on the server and outlives a restart of this resource
local FIRST <const> = 100000 -- far above the copies that other scripts count as "some number plus the player id"
local MINE <const> = GetCurrentResourceName() .. ':'

---@return table<string, integer> list '<resource>:<key>' -> number of the copy
local function read()
    return GlobalState[LIST] or {}
end

---@param list table<string, integer>
local function write(list)
    GlobalState:set(LIST, list, false)
end

---@param key string
---@return integer? bucket nil when nobody took it
function Buckets.of(key)
    return read()[MINE .. key]
end

---@param key string
---@param people boolean? true: pedestrians and traffic of the game live there too
---@return integer bucket
function Buckets.take(key, people)
    local list = read()
    local mine = list[MINE .. key]
    if mine then return mine end

    local used = {}
    for _, bucket in pairs(list) do used[bucket] = true end
    local bucket = FIRST
    while used[bucket] do bucket = bucket + 1 end

    list[MINE .. key] = bucket
    write(list)
    SetRoutingBucketPopulationEnabled(bucket, people == true)
    return bucket
end

---@param key string
function Buckets.free(key)
    local list = read()
    if not list[MINE .. key] then return end
    list[MINE .. key] = nil
    write(list)
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    local list = read()
    for key in pairs(list) do
        if key:sub(1, #MINE) == MINE then list[key] = nil end
    end
    write(list)
end)

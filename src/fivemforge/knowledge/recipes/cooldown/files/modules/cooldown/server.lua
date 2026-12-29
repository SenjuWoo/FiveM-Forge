-- Waiting times by the clock of the server's computer, kept over a restart.
--   Cooldown.left('bank')               seconds until it is ready, 0 = ready
--   Cooldown.start('bank', 3600)        for the whole city; for one person put the id of the character into the key
--   Cooldown.text(95)                   "1 min 35 s"
Cooldown = {}

local PREFIX <const> = 'cooldown:'

---@param key string
---@return integer seconds
function Cooldown.left(key)
    return math.max(0, GetResourceKvpInt(PREFIX .. key) - os.time())
end

---@param key string
---@param seconds integer
function Cooldown.start(key, seconds)
    SetResourceKvpInt(PREFIX .. key, os.time() + math.floor(seconds))
end

---@param key string
function Cooldown.clear(key) DeleteResourceKvp(PREFIX .. key) end

---@param seconds integer
---@return string
function Cooldown.text(seconds)
    if seconds >= 3600 then return ('%d h %d min'):format(seconds // 3600, seconds % 3600 // 60) end
    if seconds >= 60 then return ('%d min %d s'):format(seconds // 60, seconds % 60) end
    return ('%d s'):format(seconds)
end

-- Old entries would stay for ever: with one for each player and place that becomes a lot.
CreateThread(function()
    local handle, now, old = StartFindKvp(PREFIX), os.time(), {}
    while true do
        local key = FindKvp(handle)
        if not key then break end
        if GetResourceKvpInt(key) < now then old[#old + 1] = key end
    end
    EndFindKvp(handle)
    for _, key in ipairs(old) do DeleteResourceKvpNoSync(key) end
    if #old > 0 then FlushResourceKvp() end
end)

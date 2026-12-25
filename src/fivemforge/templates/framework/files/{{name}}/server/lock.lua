local waiting = {} ---@type table<string, table[]> who waits for a key that is taken

local function acquire(key)
    local queue = waiting[key]
    if not queue then
        waiting[key] = {}
        return
    end

    local turn = promise.new()
    queue[#queue + 1] = turn
    Citizen.Await(turn)
end

local function release(key)
    local turn = table.remove(waiting[key], 1)
    if turn then turn:resolve(true) else waiting[key] = nil end
end

---Runs fn while nobody else holds one of the keys. Every wait for the database lets other events in; a key per
---character and per account keeps their loads, saves and transfers in order, also after a quick reconnect.
---@param keys string[]
---@param fn function
---@return any ... what fn returned, or false and 'error' when it failed (the console has the reason)
function Locked(keys, fn, ...)
    table.sort(keys) -- always the same order, so two callers never wait for each other
    for _, key in ipairs(keys) do acquire(key) end

    local result = table.pack(pcall(fn, ...))
    for _, key in ipairs(keys) do release(key) end

    if not result[1] then
        print(('^1%s: %s^7'):format(table.concat(keys, ', '), result[2]))
        return false, 'error'
    end
    return table.unpack(result, 2, result.n)
end

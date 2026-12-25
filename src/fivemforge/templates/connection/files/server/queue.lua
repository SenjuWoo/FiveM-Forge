-- The last check: waits until a slot is free. Ranks stand in front, inside a rank the longest wait does.
Queue = {}

local waiting = {} ---@type Waiting[] the next one first
local entering = {} ---@type table<integer, { account: integer?, till: integer }> by temporary id: let in, still loading
local returning = {} ---@type table<integer, integer> account -> os.time() until which it stands in front
local serving = false

---@class Waiting
---@field player Connection
---@field ui GateUi
---@field points number
---@field reserved boolean
---@field since integer
---@field turn table promise
---@field text string? what the player reads now

---@param player Connection
---@return number points
---@return boolean reserved
local function rankOf(player)
    local points, reserved = 0, false
    for _, rank in ipairs(Config.Queue.Ranks) do
--@if access=discord
        local has = rank.ace and IsPlayerAceAllowed(player.src, rank.ace) or rank.role and player.roles and player.roles[rank.role]
--@else
        local has = IsPlayerAceAllowed(player.src, rank.ace)
--@end
        if has then
            points = math.max(points, rank.points)
            reserved = reserved or rank.reserved == true
        end
    end
    -- Between those without a rank and the lowest one.
    if points == 0 and (returning[player.account or 0] or 0) > os.time() then points = 0.5 end
    return points, reserved
end

---Another queue on this server decides already. Two of them would let in two people for one slot.
---@return boolean
function Queue.elsewhere()
    return GetResourceState('qbx_core') == 'started' and GetConvar('qbx:enablequeue', 'true') ~= 'false'
end

---@param account integer?
---@return integer free slots for this account; players who are still loading hold theirs
local function freeSlots(account)
    local taken, now = GetNumPlayerIndices(), os.time()
    for src, row in pairs(entering) do
        -- Too old, or the same person who gave up loading and connected again.
        if row.till < now or account and row.account == account then entering[src] = nil else taken = taken + 1 end
    end
    -- After a crash the old connection lives on for a while. Its slot belongs to the same person.
    if account and Accounts.sourceOf(account) then taken = taken - 1 end
    return GetConvarInt('sv_maxClients', 30) - taken
end

---@param row Waiting
local function letIn(row)
    entering[row.player.src] = { account = row.player.account, till = os.time() + Config.Queue.Download }
    row.turn:resolve(true)
end

local function serve()
    while #waiting > 0 do
        for i = #waiting, 1, -1 do
            if waiting[i].player.over then table.remove(waiting, i).turn:resolve(false) end
        end

        local i = 1
        while i <= #waiting do
            local row = waiting[i]
            if freeSlots(row.player.account) > (row.reserved and 0 or Config.Queue.Reserved) then
                letIn(table.remove(waiting, i))
            else
                i = i + 1
            end
        end

        for place, row in ipairs(waiting) do
            local text = locale('queue', place, #waiting, (os.time() - row.since) // 60)
            if text ~= row.text then
                row.text = text
                row.ui.say(text)
            end
        end
        Wait(1000)
    end
    serving = false
end

Gate.add('queue', function(player, ui)
    if Queue.elsewhere() then return nil end

    local points, reserved = rankOf(player)
    local row = { player = player, ui = ui, points = points, reserved = reserved, since = os.time(), turn = promise.new() }
    local place = #waiting + 1
    while place > 1 and waiting[place - 1].points < points do place = place - 1 end
    table.insert(waiting, place, row)

    if not serving then
        serving = true
        CreateThread(serve)
    end
    Citizen.Await(row.turn)
end, true)

AddEventHandler('playerJoining', function(oldId) entering[tonumber(oldId)] = nil end)

-- 1 and 3 are kicks by a script and by the server; everything else may have been the connection.
AddEventHandler('playerDropped', function(_, _, code)
    local account, now = Accounts.of(source), os.time()
    for id, till in pairs(returning) do
        if till < now then returning[id] = nil end
    end
    if account and code ~= 1 and code ~= 3 then returning[account] = now + Config.Queue.Returning end
end)

---@return { name: string, account: integer?, points: number, minutes: integer }[]
function Queue.list()
    local rows = {}
    for i, row in ipairs(waiting) do
        rows[i] = { name = row.player.name, account = row.player.account, points = row.points, minutes = (os.time() - row.since) // 60 }
    end
    return rows
end

exports('getQueue', Queue.list)

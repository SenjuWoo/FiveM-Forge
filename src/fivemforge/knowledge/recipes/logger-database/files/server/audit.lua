-- Who did what, kept in the table {{ident}}_audit: for refunds, disputes and cheaters you notice weeks later.
--   Audit.add(src, 'sale', { amount = 12000, target = buyer, data = { plate = plate } })
--   src and target: a server id, or a text such as a character id for somebody who is offline; 0 or nil is the server
-- Staff and the console read it with: {{ident}}_audit <server id, licence or action>
Audit = {}

local RESOURCE <const> = GetCurrentResourceName()
local DAYS <const> = GetConvarInt(RESOURCE .. ':audit_days', 90) -- 0 keeps everything
local SAVE_EVERY <const>, RETRY_AFTER <const> = 2000, 10000 -- ms
local PER_INSERT <const> = 100
local MAX_WAITING <const> = 5000 -- rows kept while the database is away; the oldest go first

local waiting = {} ---@type table[] rows in the order of the columns

---@param text any
---@param limit integer
---@return string
local function plain(text, limit)
    text = tostring(text):gsub('%^%d', ''):gsub('%c', ' ')
    return #text <= limit and text or text:sub(1, (utf8.offset(text, 0, limit + 1) or limit + 1) - 1)
end

---@param who integer|string|nil
---@return string id
---@return string name
local function person(who)
    if not who or who == 0 then return 'server', '' end
    if type(who) == 'string' then return plain(who, 60), '' end
    local id = GetPlayerIdentifierByType(who, 'license2') or GetPlayerIdentifierByType(who, 'license') or 'no licence'
    return id, plain(GetPlayerName(who) or 'gone', 60)
end

---@param src integer|string|nil
---@param action string short and always the same for the same thing: you search by it
---@param more { amount: number?, target: integer|string|nil, data: table? }?
function Audit.add(src, action, more)
    more = more or {}
    local id, name = person(src)
    local target = more.target and person(more.target) or ''
    if #waiting >= MAX_WAITING then table.remove(waiting, 1) end
    waiting[#waiting + 1] = { os.time(), plain(action, 40), id, name, target, math.floor(more.amount or 0), json.encode(more.data or {}) }
end

---@param rows table[]
---@return string
---@return any[]
local function insert(rows)
    local values = {}
    for _, row in ipairs(rows) do table.move(row, 1, #row, #values + 1, values) end
    return 'INSERT INTO {{ident}}_audit (happened_at, action, who, who_name, target, amount, data) VALUES '
        .. ('(FROM_UNIXTIME(?), ?, ?, ?, ?, ?, ?)'):rep(#rows, ', '), values
end

---@return table[]
local function take()
    local rows = table.move(waiting, 1, math.min(PER_INSERT, #waiting), 1, {})
    waiting = table.move(waiting, #rows + 1, #waiting, 1, {})
    return rows
end

local function save()
    while #waiting > 0 do
        local rows = take()
        if not pcall(MySQL.insert.await, insert(rows)) then
            if not pcall(MySQL.scalar.await, 'SELECT 1') then -- the database is away
                waiting = table.move(waiting, 1, #waiting, #rows + 1, rows)
                return Wait(RETRY_AFTER)
            end
            for _, row in ipairs(rows) do print(('^1%s: not saved, a value does not fit: %s^7'):format(RESOURCE, json.encode(row))) end
        end
    end
end

local function deleteOld()
    if DAYS <= 0 then return end
    repeat -- in small steps, so that nobody waits for the table
        local gone = MySQL.update.await('DELETE FROM {{ident}}_audit WHERE happened_at < NOW() - INTERVAL ? DAY LIMIT 1000', { DAYS })
        Wait(100)
    until gone < 1000
end

CreateThread(function()
    MySQL.ready.await()
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_audit (
            id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
            happened_at DATETIME NOT NULL,
            action VARCHAR(40) NOT NULL,
            who VARCHAR(60) NOT NULL,
            who_name VARCHAR(60) NOT NULL,
            target VARCHAR(60) NOT NULL,
            amount BIGINT NOT NULL,
            data LONGTEXT NOT NULL,
            KEY idx_happened_at (happened_at),
            KEY idx_action (action),
            KEY idx_who (who),
            KEY idx_target (target)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
    ]])

    local cleanAt = 0
    while true do
        if os.time() >= cleanAt then
            cleanAt = os.time() + 86400
            pcall(deleteOld) -- fails while the database is away; oxmysql has printed why
        end
        Wait(SAVE_EVERY)
        save()
    end
end)

local function saveNow() -- does not wait for the answer: there is no time left
    while #waiting > 0 do MySQL.insert(insert(take())) end
end

AddEventHandler('txAdmin:events:serverShuttingDown', saveNow)
AddEventHandler('onResourceStop', function(resource)
    if resource == RESOURCE then saveNow() end
end)

RegisterCommand('{{ident}}_audit', function(src, args)
    local function say(text)
        if src == 0 then return print(text) end
        TriggerClientEvent('chat:addMessage', src, { args = { 'Audit', text } })
    end

    local key = table.concat(args, ' ')
    if key == '' then return say('Usage: {{ident}}_audit <server id, licence or action>') end
    local id = math.tointeger(tonumber(key))
    if id and GetPlayerName(id) then key = person(id) end

    local rows = MySQL.query.await([[
        SELECT DATE_FORMAT(happened_at, '%Y-%m-%d %H:%i') AS moment, action, who, who_name, target, amount, data
        FROM {{ident}}_audit WHERE who = ? OR target = ? OR action = ? ORDER BY id DESC LIMIT 20
    ]], { key, key, key })
    if #rows == 0 then return say(('Nothing about %s.'):format(key)) end
    for _, row in ipairs(rows) do
        say(('%s | %s | %s %s | %s | %d | %s'):format(row.moment, row.action, row.who_name, row.who, row.target, row.amount, row.data))
    end
end, true) -- restricted: needs the ace command.{{ident}}_audit

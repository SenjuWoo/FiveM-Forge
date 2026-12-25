-- What staff must be able to look up later: money, items, staff actions, refused requests. One line per event.
--   Log.info(src, 'claimed', 'took the supplies', { point = 'airport', cash = 250 })        also Log.warn and Log.alert
-- Always goes to the server console, and to Discord when the convar {{name}}:webhook is set.
Log = {}

local RESOURCE <const> = GetCurrentResourceName()
local COLOURS <const> = { info = 0x3B82F6, warn = 0xF59E0B, alert = 0xEF4444 }
local PER_MESSAGE <const> = 10 -- embeds Discord takes in one message
local MESSAGE_SIZE <const> = 6000 -- characters of all embeds of one message together
local MAX_WAITING <const> = 500 -- entries kept while Discord is down; the oldest go first

local webhook = GetConvar(RESOURCE .. ':webhook', '')
local queue, dropped = {}, 0
local sending, tries = false, 0

---@param text string
---@param limit integer
---@return string
local function cut(text, limit)
    if #text <= limit then return text end
    return text:sub(1, (utf8.offset(text, 0, limit + 1) or limit + 1) - 1) .. '...' -- never half a character
end

---Text from players without colour codes and line breaks: nobody writes a second line into the console with a name.
---@param value any
---@param limit integer
---@return string
local function plain(value, limit)
    local text = tostring(value):gsub('%^%d', ''):gsub('%c', ' ')
    return cut(text, limit)
end

---For Discord: the same text without markdown and mentions.
---@param text string
---@return string
local function escaped(text)
    return (text:gsub('([%*_`~|>@\\%[%]])', '\\%1'))
end

---@param src integer? 0 or nil: the server itself
---@return string
local function who(src)
    if not src or src == 0 then return 'server' end
    local id = GetPlayerIdentifierByType(src, 'license2') or GetPlayerIdentifierByType(src, 'license') or 'no licence'
    return ('%s [%d] %s'):format(plain(GetPlayerName(src) or 'gone', 40), src, id)
end

---@param headers table<string, any>?
---@param name string in lower case, as Discord sends them
---@return string?
local function header(headers, name)
    for key, value in pairs(headers or {}) do
        if key:lower() == name then return type(value) == 'table' and value[1] or value end
    end
end

local flush

---@param batch table
---@param status integer
---@param headers table<string, any>
---@param problem string? for a status of 400 and above the answer of Discord is only in here
local function answered(batch, status, headers, problem)
    sending = false
    local wait = 0.5 -- seconds
    if status == 200 or status == 204 then
        tries = 0
        dropped = dropped - batch.dropped
        if header(headers, 'x-ratelimit-remaining') == '0' then wait = tonumber(header(headers, 'x-ratelimit-reset-after')) or 1 end
    elseif status == 401 or status == 403 or status == 404 then
        webhook, queue = '', {}
        print(('^1%s: Discord refuses the webhook (%d). Logs go to the console only.^7'):format(RESOURCE, status))
    elseif status == 400 then -- the message itself is wrong: sending it again changes nothing
        print(('^1%s: Discord refuses a log message: %s^7'):format(RESOURCE, problem or 'no reason given'))
    else -- 429, 5xx or no connection: back to the front of the queue, and wait as long as Discord says
        tries = tries + 1
        if tries == 5 then print(('^3%s: Discord does not answer (%d), the logs for it wait^7'):format(RESOURCE, status)) end
        queue = table.move(queue, 1, #queue, #batch + 1, table.move(batch, 1, #batch, 1, {}))
        wait = tonumber((problem or ''):match('"retry_after"%s*:%s*([%d%.]+)')) or math.min(60, 2 ^ tries)
    end
    if #queue > 0 then SetTimeout(math.ceil(wait * 1000) + 50, flush) end
end

function flush()
    if sending or webhook == '' or #queue == 0 then return end

    sending = true
    local batch, embeds, size = { dropped = dropped }, {}, 0
    local footer = RESOURCE .. (dropped > 0 and (' - %d older entries lost'):format(dropped) or '')
    for i = 1, math.min(PER_MESSAGE, #queue) do
        local entry = queue[i]
        size = size + #entry.event + #entry.text + #footer
        if size > MESSAGE_SIZE then break end
        batch[i] = entry
        embeds[i] = { title = entry.event, description = entry.text, color = COLOURS[entry.level], timestamp = entry.at, footer = { text = footer } }
    end
    queue = table.move(queue, #batch + 1, #queue, 1, {})
    PerformHttpRequest(webhook, function(status, _, headers, problem) answered(batch, status, headers, problem) end, 'POST',
        json.encode({ embeds = embeds, allowed_mentions = { parse = {} } }), { ['Content-Type'] = 'application/json' })
end

---@param level 'info'|'warn'|'alert'
---@param src integer?
---@param event string
---@param message string
---@param data table<string, any>? short facts, printed in the order of their names
local function add(level, src, event, message, data)
    local facts = {}
    for key, value in pairs(data or {}) do
        facts[#facts + 1] = ('%s=%s'):format(key, plain(type(value) == 'table' and json.encode(value) or value, 120))
    end
    table.sort(facts)

    local person = who(src)
    event, message = plain(event, 100), plain(message, 500)
    local line = ('%s | %s | %s | %s'):format(event, person, message, table.concat(facts, ' '))
    print((level == 'info' and '%s' or level == 'warn' and '^3%s^7' or '^1%s^7'):format(line))
    if webhook == '' then return end

    if #queue >= MAX_WAITING then
        table.remove(queue, 1)
        dropped = dropped + 1
    end
    queue[#queue + 1] = {
        level = level,
        event = event,
        text = cut(escaped(('%s\n%s\n%s'):format(person, message, table.concat(facts, '\n'))), 3000),
        at = os.date('!%Y-%m-%dT%H:%M:%SZ'),
    }
    if #queue == 1 and not sending then SetTimeout(1000, flush) end -- a second later, so that events of one moment travel together
end

function Log.info(src, event, message, data) add('info', src, event, message, data) end
function Log.warn(src, event, message, data) add('warn', src, event, message, data) end
function Log.alert(src, event, message, data) add('alert', src, event, message, data) end

AddEventHandler('onResourceStop', function(resource)
    if resource == RESOURCE then flush() end -- the request still leaves; its answer is not read any more
end)

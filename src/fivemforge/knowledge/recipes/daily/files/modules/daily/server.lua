-- Tasks for the day and the week. Which ones a player gets follows from the date and the character, so nothing has to be drawn or
-- saved before he does something, and asking again gives the same ones.
Daily = {}

local KEY <const> = 'daily:'
local PLAYING_MS <const> = 10 * 60 * 1000
local SPANS <const> = { 'day', 'week' }
local config <const> = Config.Daily

---@class Mine
---@field day integer
---@field week integer
---@field did table<string, integer> progress by task
---@field got table<string, true> collected
---@field streak integer
---@field last integer? the last day on which everything was collected

local people = {} ---@type table<string, Mine>

Activity.offer('playing')

---@return integer day days since 1970, changing at config.hour
---@return integer week
local function now()
    local t = os.date('*t', os.time() - config.hour * 3600)
    local day = os.time({ year = t.year, month = t.month, day = t.day, hour = 12 }) // 86400
    return day, (day + 3) // 7 -- 1 January 1970 was a Thursday
end
Daily.now = now

---@param src integer
---@return Mine? mine
---@return string? id
local function of(src)
    local id = Framework.charId(src)
    if not id then return nil end
    local mine = people[id] or json.decode(GetResourceKvpString(KEY .. id) or 'null') or { day = 0, week = 0, did = {}, got = {}, streak = 0 }
    people[id] = mine
    local day, week = now()
    for span, number in pairs({ day = day, week = week }) do
        if mine[span] ~= number then
            mine[span] = number
            for _, field in ipairs({ 'did', 'got' }) do
                for key in pairs(mine[field]) do
                    if key:sub(1, #span) == span then mine[field][key] = nil end
                end
            end
        end
    end
    if mine.last and mine.last < day - 1 then mine.streak = 0 end
    return mine, id
end

---@param id string
---@param mine Mine
local function save(id, mine) SetResourceKvp(KEY .. id, json.encode(mine)) end

---The tasks of one character for a day or a week: { key, activity, amount, label, reward }.
---@param id string
---@param span 'day'|'week'
---@param number integer
---@return table[]
local function tasks(id, span, number)
    local seed = number
    for i = 1, #id do seed = (seed * 31 + id:byte(i)) % 2147483647 end
    local pool, out, taken = {}, {}, {}
    for i, task in ipairs(config.tasks[span]) do
        if Activity.exists(task.activity) then pool[#pool + 1] = { key = ('%s%d'):format(span, i), task = task } end
    end
    while #out < config[span] and #pool > 0 do
        seed = seed * 48271 % 2147483647
        local entry = table.remove(pool, seed % #pool + 1)
        if not taken[entry.task.activity] then -- not two tasks about the same thing
            taken[entry.task.activity] = true
            out[#out + 1] = entry
        end
    end
    return out
end

Activity.on(function(src, kind, amount)
    local mine, id = of(src)
    if not mine then return end
    for _, span in ipairs(SPANS) do
        for _, entry in ipairs(tasks(id, span, mine[span])) do
            local task, before = entry.task, mine.did[entry.key] or 0
            if (task.activity == kind or task.activity == 'any' and kind ~= 'playing') and before < task.amount then
                mine.did[entry.key] = math.min(task.amount, before + amount)
                if mine.did[entry.key] == task.amount then
                    TriggerClientEvent('ox_lib:notify', src, { description = locale('daily_done', locale(task.label, task.amount), config.command), type = 'success' })
                end
            end
        end
    end
    save(id, mine)
end)

---@param src integer
---@param span 'day'|'week'
---@return table?
function Daily.window(src, span)
    local mine, id = of(src)
    if not mine then return nil end
    local rows = {}
    for _, entry in ipairs(tasks(id, span, mine[span])) do
        local task, did, got = entry.task, mine.did[entry.key] or 0, mine.got[entry.key]
        rows[#rows + 1] = {
            id = entry.key, title = locale(task.label, task.amount), bar = did / task.amount, plate = ('%d / %d'):format(did, task.amount),
            button = not got and did >= task.amount and locale('daily_collect'), text = got and locale('daily_collected') or nil,
        }
    end
    return {
        title = locale('daily_title'), text = mine.streak > 0 and locale('daily_streak', mine.streak) or nil, rows = rows, tab = span,
        tabs = { { id = 'day', label = locale('daily_day') }, { id = 'week', label = locale('daily_week') } },
    }
end

---@param src integer
---@param span 'day'|'week'
---@param key string
---@return string? text
---@return boolean? good
function Daily.collect(src, span, key)
    local mine, id = of(src)
    if not mine then return end
    local all, wanted = tasks(id, span, mine[span]), nil
    for _, entry in ipairs(all) do
        if entry.key == key then wanted = entry.task end
    end
    if not wanted or mine.got[key] or (mine.did[key] or 0) < wanted.amount then return end

    mine.got[key] = true -- before the reward, which may wait
    local ok, text = Reward.give(src, wanted.reward, 'daily')
    if not ok then
        mine.got[key] = nil
        return text, false
    end
    local complete = span == 'day' and mine.last ~= mine.day
    for _, entry in ipairs(all) do complete = complete and mine.got[entry.key] == true end
    if complete then
        mine.streak, mine.last = mine.streak + 1, mine.day
        local _, bonus = Reward.give(src, config.streak[mine.streak], 'daily streak')
        if bonus ~= '' then text = text .. '. ' .. locale('daily_bonus', mine.streak, bonus) end
    end
    save(id, mine)
    return text, true
end

RegisterCommand(config.command, function(src)
    if src == 0 then return end
    local span = 'day'
    local first = Daily.window(src, span)
    if not first then return end
    Menu.show(src, first, function(_, picked)
        if picked == 'day' or picked == 'week' then
            span = picked
            return Daily.window(src, span)
        end
        local text, good = Daily.collect(src, span, picked)
        return Daily.window(src, span), text, good
    end)
end, false)

CreateThread(function()
    while true do
        Wait(PLAYING_MS)
        for _, player in ipairs(GetPlayers()) do Activity.done(tonumber(player) --[[@as integer]], 'playing') end
    end
end)

AddEventHandler('playerDropped', function()
    local id = Framework.charId(source)
    if id then people[id] = nil end
end)

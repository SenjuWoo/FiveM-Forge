-- Runs things at set times, and once afterwards when the server was off at that moment.
--   Schedule.daily('wages', '18:00', fn)            Schedule.weekly('race', 'sat', '20:30', fn)
--   Schedule.every('market', 45, fn)                minutes, counted across restarts
-- fn gets the time it was due as os.time(). The id is what the last run is saved under: never use one twice.
Schedule = {}

local DAYS <const> = { sun = 1, mon = 2, tue = 3, wed = 4, thu = 5, fri = 6, sat = 7 }
local jobs = {} ---@type table<string, { due: (fun(now: integer, last: integer): integer), fn: function }>

---@param clock string 'HH:MM'
---@return integer hour
---@return integer minute
local function parse(clock)
    local hour, minute = tostring(clock):match('^(%d%d?):(%d%d)$')
    hour, minute = tonumber(hour), tonumber(minute)
    if not hour or hour > 23 or minute > 59 then error(('%q is not a time like 18:30'):format(clock), 3) end
    return hour, minute
end

---@param id string
---@param due fun(now: integer, last: integer): integer the newest moment it should have run at, or one that is still to come
---@param fn fun(due: integer)
local function add(id, due, fn)
    if jobs[id] then error(('the schedule %q exists twice'):format(id), 3) end
    jobs[id] = { due = due, fn = fn }

    local key = 'schedule:' .. id
    if GetResourceKvpInt(key) == 0 then SetResourceKvpInt(key, os.time()) end -- new: nothing was missed yet
end

---@param now integer
---@param daysBack integer
---@param hour integer
---@param minute integer
---@return integer
local function at(now, daysBack, hour, minute)
    local day = os.date('*t', now)
    return os.time({ year = day.year, month = day.month, day = day.day - daysBack, hour = hour, min = minute, sec = 0 })
end

---@param id string
---@param clock string 'HH:MM'
---@param fn fun(due: integer)
function Schedule.daily(id, clock, fn)
    local hour, minute = parse(clock)
    add(id, function(now)
        local today = at(now, 0, hour, minute)
        return today <= now and today or at(now, 1, hour, minute)
    end, fn)
end

---@param id string
---@param day 'mon'|'tue'|'wed'|'thu'|'fri'|'sat'|'sun'
---@param clock string 'HH:MM'
---@param fn fun(due: integer)
function Schedule.weekly(id, day, clock, fn)
    local hour, minute = parse(clock)
    local wanted = DAYS[day] or error(('%q is not a day like sat'):format(day), 2)
    add(id, function(now)
        local back = (os.date('*t', now).wday - wanted) % 7
        local latest = at(now, back, hour, minute)
        return latest <= now and latest or at(now, back + 7, hour, minute)
    end, fn)
end

---@param id string
---@param minutes integer
---@param fn fun(due: integer)
function Schedule.every(id, minutes, fn)
    if type(minutes) ~= 'number' or minutes < 1 then error('the interval must be 1 minute or more', 2) end
    add(id, function(_, last) return last + math.floor(minutes * 60) end, fn)
end

CreateThread(function()
    while true do
        local now = os.time()
        for id, job in pairs(jobs) do
            local key = 'schedule:' .. id
            local last = GetResourceKvpInt(key)
            local due = job.due(now, last)
            if due > last and due <= now then
                SetResourceKvpInt(key, now) -- saved first: a job that fails or crashes the server does not run twice
                CreateThread(function() job.fn(due) end)
            end
        end
        Wait(15000)
    end
end)

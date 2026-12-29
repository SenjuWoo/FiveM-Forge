-- Who may do something: a table in a config, checked on the server.
--   local ok, why = Can.check(src, { job = 'police', item = 'lockpick', hour = { 22, 5 } })     why is a text for the player
--
--   job = 'police'                    on duty, any grade;    job = { police = 2, sheriff = 0 }  from that grade on
--   item = 'lockpick'                 has it;                item = { lockpick = 2, rope = 1 }  has that many of each
--   cash = 500                        carries that much money
--   hour = { 22, 5 }                  from 22:00 until 5:00 on the clock of the server's computer
--   onDuty = { police = 2 }           that many people work there now
--   players = 10                      that many people are on the server
--   ace = 'town.vip'                  add_ace group.vip town.vip allow   in server.cfg
-- Other modules add rules: Can.rule('skill', function(src, value) return ok, detail end, 'text_key')
Can = {}

local rules = {} ---@type table<string, { test: (fun(src: integer, value: any): boolean, any), text: string }>
local told = {} ---@type table<string, true>

---@param name string the word in the config
---@param test fun(src: integer, value: any): boolean, any true when the player may; the second value goes into the text
---@param text string key in locales/, with one %s for the second value
function Can.rule(name, test, text) rules[name] = { test = test, text = text } end

---@param src integer
---@param needs table<string, any>?
---@return boolean ok
---@return string? why
function Can.check(src, needs)
    for name, value in pairs(needs or {}) do
        local rule = rules[name]
        if not rule then
            -- A word nobody knows must not open the door: it is a typing error, or its module is missing.
            if not told[name] then print(('^1a config asks for %q, and no module knows that condition: nobody gets in^7'):format(name)) end
            told[name] = true
            return false, locale('can_unknown')
        end
        local ok, detail = rule.test(src, value)
        if not ok then return false, locale(rule.text, detail) end
    end
    return true
end

Can.rule('job', function(src, wanted)
    local job = Framework.job(src)
    local least = job and (type(wanted) == 'table' and wanted[job.name] or wanted == job.name and 0)
    return least and job.duty and job.grade >= least or false
end, 'can_job')

Can.rule('item', function(src, wanted)
    if type(wanted) == 'string' then wanted = { [wanted] = 1 } end
    for item, count in pairs(wanted) do
        if Framework.itemCount(src, item) < count then return false, ('%dx %s'):format(count, (item:gsub('_', ' '))) end
    end
    return true
end, 'can_item')

Can.rule('cash', function(src, amount) return Framework.getMoney(src, 'cash') >= amount, amount end, 'can_cash')

Can.rule('hour', function(_, span)
    local from, to, now = span[1], span[2], tonumber(os.date('%H'))
    local inside = now >= from and now < to
    if from > to then inside = now >= from or now < to end -- over midnight
    return inside, ('%02d:00 - %02d:00'):format(from, to)
end, 'can_hour')

Can.rule('ace', function(src, right) return IsPlayerAceAllowed(tostring(src), right) and true or false end, 'can_ace')

Can.rule('players', function(_, count) return #GetPlayers() >= count end, 'can_players')

Can.rule('onDuty', function(_, jobs)
    for job, count in pairs(jobs) do
        if Framework.onDuty(job) < count then return false end
    end
    return true
end, 'can_onDuty')

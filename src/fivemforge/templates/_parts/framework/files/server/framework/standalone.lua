--@if framework=auto
if Framework.name ~= 'standalone' then return end

--@else
---@class Framework
Framework = { name = 'standalone' }

--@end
-- Without a framework: money, things and a job for every player, kept in the key-value store of this resource under the licence of the
-- player. Another resource has pockets of its own, so put modules that share money into one resource. With a framework this file sleeps.
--   /pockets shows a player what he has, /use <thing> uses it.
--   Admins and the server console: /setjob <id> <job> <grade>, /givecash <id> <amount>, /givething <id> <thing> <count>
local START <const> = { cash = 500, bank = 2000 }
local MOST <const> = 100 -- pieces of one thing a player can carry

---@class Pockets
---@field cash integer
---@field bank integer
---@field things table<string, integer>
---@field job { name: string, grade: integer, duty: boolean }

local pockets = {} ---@type table<string, Pockets>
local jobChanged = {} ---@type fun(src: integer, job: table?)[]
local uses = {} ---@type table<string, fun(src: integer)[]>

---The id a character is saved under, or nil while no character is loaded.
---@param src integer
---@return string?
function Framework.charId(src)
    return GetPlayerIdentifierByType(tostring(src), 'license2') or GetPlayerIdentifierByType(tostring(src), 'license')
end

---@param src integer
---@return Pockets?
local function of(src)
    local id = Framework.charId(src)
    if not id then return nil end
    if not pockets[id] then
        pockets[id] = json.decode(GetResourceKvpString('pockets:' .. id) or 'null')
            or { cash = START.cash, bank = START.bank, things = {}, job = { name = 'unemployed', grade = 0, duty = false } }
    end
    return pockets[id]
end

---Lets fn change what a player has, and saves it unless fn returns false.
---@param src integer
---@param fn fun(mine: Pockets): boolean?
---@return boolean
local function change(src, fn)
    local mine = of(src)
    if not mine or fn(mine) == false then return false end
    SetResourceKvp('pockets:' .. Framework.charId(src), json.encode(mine))
    return true
end

---@param mine Pockets
---@param item string
---@param count integer
local function put(mine, item, count)
    local now = (mine.things[item] or 0) + count
    mine.things[item] = now > 0 and now or nil
end

---Calls fn(src) after a character was loaded, and for everybody who is playing already when this resource starts.
---@param fn fun(src: integer)
function Framework.onLoad(fn)
    AddEventHandler('playerJoining', function() fn(source) end)
    CreateThread(function()
        for _, id in ipairs(GetPlayers()) do fn(tonumber(id) --[[@as integer]]) end
    end)
end

---Calls fn(src) when a character leaves the city: back to the selection, or the player is gone. Framework.charId may be nil by then.
---@param fn fun(src: integer)
function Framework.onLeave(fn)
    AddEventHandler('playerDropped', function() fn(source) end)
end

---Without characters there is no name to show: the name of the account belongs to the player, not to the person in the city.
---@param src integer
---@return string?
function Framework.charName(src)
    return Framework.charId(src) and ('ID %d'):format(src)
end

---@param src integer
---@return { name: string, label: string, grade: integer, gradeLabel: string, duty: boolean, boss: boolean }?
function Framework.job(src)
    local mine = of(src)
    if not mine then return nil end
    local job = mine.job
    return { name = job.name, label = job.name, grade = job.grade, gradeLabel = tostring(job.grade), duty = job.duty, boss = false }
end

---Calls fn(src, job) after a character was loaded and after its job, grade or duty changed; without a job when it left.
---@param fn fun(src: integer, job: table?)
function Framework.onJobChange(fn)
    jobChanged[#jobChanged + 1] = fn
    Framework.onLoad(function(src) fn(src, Framework.job(src)) end)
    Framework.onLeave(function(src) fn(src, nil) end)
end

---@param src integer
---@param name string?
---@param grade integer?
---@param duty boolean
---@return boolean
local function setJob(src, name, grade, duty)
    local done = change(src, function(mine) mine.job = { name = name or mine.job.name, grade = grade or mine.job.grade, duty = duty } end)
    for _, fn in ipairs(done and jobChanged or {}) do fn(src, Framework.job(src)) end
    return done
end

---@param src integer
---@param onDuty boolean
function Framework.setDuty(src, onDuty)
    setJob(src, nil, nil, onDuty)
end

---How many players with this job are on duty.
---@param jobName string
---@return integer
function Framework.onDuty(jobName)
    local count = 0
    for _, id in ipairs(GetPlayers()) do
        local job = Framework.job(tonumber(id) --[[@as integer]])
        if job and job.name == jobName and job.duty then count = count + 1 end
    end
    return count
end

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string
---@return boolean
function Framework.addMoney(src, account, amount, reason)
    return change(src, function(mine) mine[account] = mine[account] + amount end)
end

---@param src integer
---@param account 'cash'|'bank'
---@return integer
function Framework.getMoney(src, account)
    local mine = of(src)
    return mine and mine[account] or 0
end

---Takes the money and returns true, or returns false and takes nothing.
---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string
---@return boolean
function Framework.removeMoney(src, account, amount, reason)
    return change(src, function(mine)
        if mine[account] < amount then return false end
        mine[account] = mine[account] - amount
    end)
end

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.canCarry(src, item, count)
    local mine = of(src)
    return mine ~= nil and (mine.things[item] or 0) + count <= MOST
end

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.addItem(src, item, count)
    return Framework.canCarry(src, item, count) and change(src, function(mine) put(mine, item, count) end)
end

---@param src integer
---@param item string
---@return integer
function Framework.itemCount(src, item)
    local mine = of(src)
    return mine and mine.things[item] or 0
end

---Takes the items and returns true, or returns false and takes nothing.
---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.removeItem(src, item, count)
    return Framework.itemCount(src, item) >= count and change(src, function(mine) put(mine, item, -count) end)
end

---Whether the inventory of this server has the item. Without an inventory every name is one.
---@param item string
---@return boolean
function Framework.itemKnown(item)
    return type(item) == 'string'
end

---Puts back what was just taken, when the step after it failed.
---@param src integer
---@param item string
---@param count integer
function Framework.returnItem(src, item, count)
    change(src, function(mine) put(mine, item, count) end)
end

---@param src integer
---@param item string
---@return boolean
function Framework.hasItem(src, item)
    return Framework.itemCount(src, item) > 0
end

---Calls fn(src) when a player uses the item, which stays in the inventory.
---@param item string
---@param fn fun(src: integer)
function Framework.onUse(item, fn)
    uses[item] = uses[item] or {}
    table.insert(uses[item], fn)
end

RegisterCommand('pockets', function(src)
    local mine = src ~= 0 and of(src)
    if not mine then return end
    local rows = { ('$%d cash, $%d bank, %s %d'):format(mine.cash, mine.bank, mine.job.name, mine.job.grade) }
    for item, count in pairs(mine.things) do rows[#rows + 1] = ('%dx %s'):format(count, item) end
    TriggerClientEvent('chat:addMessage', src, { args = { table.concat(rows, ' | ') } })
end, false)

RegisterCommand('use', function(src, args)
    local item = args[1]
    if src == 0 or not item or not Framework.hasItem(src, item) then return end
    for _, fn in ipairs(uses[item] or {}) do fn(src) end
end, false)

RegisterCommand('setjob', function(_, args)
    local target, name, grade = tonumber(args[1]), args[2] or '', math.tointeger(tonumber(args[3] or 0))
    if not target or not name:match('^[%w_-]+$') or not grade or not setJob(target, name, grade, true) then
        print('/setjob <player id> <job> <grade>')
    end
end, true)

RegisterCommand('givecash', function(_, args)
    local target, amount = tonumber(args[1]), math.tointeger(tonumber(args[2]))
    if not target or not amount or amount < 1 or not Framework.addMoney(target, 'cash', amount, 'admin') then
        print('/givecash <player id> <amount>')
    end
end, true)

RegisterCommand('givething', function(_, args)
    local target, item, count = tonumber(args[1]), args[2], math.tointeger(tonumber(args[3] or 1))
    if not target or not item or not count or count < 1 or not Framework.addItem(target, item, count) then
        print('/givething <player id> <thing> <count>')
    end
end, true)

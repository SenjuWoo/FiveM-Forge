--@if framework=auto
if Framework.name ~= 'ox' then return end

--@else
---@class Framework
Framework = {}

--@end
local core = exports.ox_core -- the same exports @ox_core/lib/init.lua calls
--@if uses_items=yes
local inventory = exports.ox_inventory
--@end

---The id a character is saved under, or nil while no character is loaded.
---@param src integer
---@return string?
function Framework.charId(src)
    local player = core:GetPlayer(src)
    return player and player.charId and tostring(player.charId)
end
--@if uses_session=yes

---Calls fn(src) after a character was loaded, and for everybody who is playing already when this resource starts.
---@param fn fun(src: integer)
function Framework.onLoad(fn)
    AddEventHandler('ox:playerLoaded', function(src) fn(src) end)
    CreateThread(function()
        for _, id in ipairs(GetPlayers()) do
            local src = tonumber(id) --[[@as integer]]
            if Framework.charId(src) then fn(src) end
        end
    end)
end

---Calls fn(src) when a character leaves the city: back to the selection, or the player is gone. Framework.charId may be nil by then.
---@param fn fun(src: integer)
function Framework.onLeave(fn)
    AddEventHandler('ox:playerLogout', function(src) fn(src) end)
    AddEventHandler('playerDropped', function() fn(source) end)
end
--@end
--@if uses_name=yes

---@param src integer
---@return string?
function Framework.charName(src)
    return Framework.charId(src) and core:CallPlayer(src, 'get', 'name')
end
--@end
--@if uses_job=yes

---The group of the type job. Its grades start at 1.
---@param src integer
---@return { name: string, label: string, grade: integer, gradeLabel: string, duty: boolean, boss: boolean }?
function Framework.job(src)
    local found = Framework.charId(src) and core:CallPlayer(src, 'getGroupByType', 'job')
    if not found or not found[1] then return nil end

    local name, grade = found[1], found[2]
    local group = GlobalState['group.' .. name]
    local roles = group.accountRoles or {}
    return {
        name = name,
        label = group.label,
        grade = grade,
        gradeLabel = group.grades[grade],
        duty = core:CallPlayer(src, 'get', 'activeGroup') == name,
        boss = (roles[grade] or roles[tostring(grade)]) == 'owner',
    }
end

---Calls fn(src, job) after a character was loaded and after its job, grade or duty changed; without a job when it left.
---@param fn fun(src: integer, job: table?)
function Framework.onJobChange(fn)
    local function changed(src) fn(src, Framework.job(src)) end
    AddEventHandler('ox:playerLoaded', changed)
    AddEventHandler('ox:setGroup', changed)
    AddEventHandler('ox:setActiveGroup', changed)
    AddEventHandler('ox:playerLogout', function(src) fn(src, nil) end)
end
--@end
--@if uses_duty=yes

---@param src integer
---@param onDuty boolean
function Framework.setDuty(src, onDuty)
    local job = Framework.job(src)
    if job then core:CallPlayer(src, 'setActiveGroup', onDuty and job.name or nil) end
end
--@end
--@if uses_count=yes

---How many players with this job are on duty.
---@param jobName string
---@return integer
function Framework.onDuty(jobName)
    return GlobalState[jobName .. ':activeCount'] or 0
end
--@end
--@if uses_staff=yes

---@param jobName string
---@return { grade: integer, label: string }[] grades the lowest one first
function Framework.grades(jobName)
    local group = GlobalState['group.' .. jobName]
    local list = {}
    for grade, label in ipairs(group and group.grades or {}) do list[grade] = { grade = grade, label = label } end
    return list
end

---Everybody with this job, also characters that are not in the city.
---@param jobName string
---@return { id: string, name: string, grade: integer }[]
function Framework.staff(jobName)
    local rows = MySQL.query.await([[
        SELECT c.charId, c.fullName, g.grade FROM character_groups g
        JOIN characters c ON c.charId = g.charId WHERE g.name = ? AND c.deleted IS NULL
    ]], { jobName })
    local list = {}
    for i, row in ipairs(rows) do
        list[i] = { id = tostring(row.charId), name = row.fullName, grade = row.grade }
    end
    return list
end

---Gives a character the job and grade; without a grade it leaves the job. Works while the character is away.
---@param charId string
---@param jobName string
---@param grade integer?
---@return boolean
function Framework.setJob(charId, jobName, grade)
    local player = core:GetPlayerFromCharId(tonumber(charId))
    if player then
        local current = core:CallPlayer(player.source, 'getGroupByType', 'job')
        if current and current[1] and (not grade or current[1] ~= jobName) then core:CallPlayer(player.source, 'setGroup', current[1], 0) end
        return not grade or core:CallPlayer(player.source, 'setGroup', jobName, grade) == true
    end

    MySQL.update.await([[
        DELETE FROM character_groups WHERE charId = ? AND name IN (SELECT name FROM ox_groups WHERE type = 'job')
    ]], { tonumber(charId) })
    return not grade or MySQL.update.await('INSERT INTO character_groups (charId, name, grade) VALUES (?, ?, ?)', { tonumber(charId), jobName, grade }) == 1
end
--@end
--@if uses_money=yes|uses_pay=yes|uses_balance=yes

---@param src integer
---@return integer?
local function bankAccount(src)
    local player = core:GetPlayer(src)
    local account = player and player.charId and core:GetCharacterAccount(player.charId)
    return account and account.accountId
end
--@end
--@if uses_money=yes

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string
---@return boolean
function Framework.addMoney(src, account, amount, reason)
    if account == 'cash' then return (exports.ox_inventory:AddItem(src, 'money', amount)) == true end

    local id = bankAccount(src)
    return id ~= nil and core:CallAccount(id, 'addBalance', { amount = amount, message = reason }).success == true
end
--@end
--@if uses_balance=yes

---@param src integer
---@param account 'cash'|'bank'
---@return integer
function Framework.getMoney(src, account)
    if account == 'cash' then return exports.ox_inventory:GetItemCount(src, 'money') or 0 end

    local id = bankAccount(src)
    return id and core:CallAccount(id, 'get', 'balance') or 0
end
--@end
--@if uses_pay=yes

---Takes the money and returns true, or returns false and takes nothing.
---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string
---@return boolean
function Framework.removeMoney(src, account, amount, reason)
    if account == 'cash' then return (exports.ox_inventory:RemoveItem(src, 'money', amount)) == true end

    local id = bankAccount(src)
    return id ~= nil and core:CallAccount(id, 'removeBalance', { amount = amount, message = reason }).success == true
end
--@end
--@if uses_items=yes

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.canCarry(src, item, count)
    return inventory:CanCarryItem(src, item, count) == true
end

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.addItem(src, item, count)
    return Framework.canCarry(src, item, count) and (inventory:AddItem(src, item, count)) == true
end
--@end
--@if uses_take=yes

---@param src integer
---@param item string
---@return integer
function Framework.itemCount(src, item)
    return inventory:GetItemCount(src, item) or 0
end

---Takes the items and returns true, or returns false and takes nothing.
---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.removeItem(src, item, count)
    return Framework.itemCount(src, item) >= count and (inventory:RemoveItem(src, item, count)) == true
end
--@end
--@if uses_known=yes

---Whether the inventory of this server has the item. Ask at the start: then the owner finds a typing error, not a player.
---@param item string
---@return boolean
function Framework.itemKnown(item)
    return inventory:Items(item) ~= nil
end
--@end
--@if uses_return=yes

---Puts back what was just taken, when the step after it failed.
---@param src integer
---@param item string
---@param count integer
function Framework.returnItem(src, item, count)
    inventory:AddItem(src, item, count)
end
--@end
--@if uses_usable=yes

local usable = {} ---@type table<string, fun(src: integer)>

---@param src integer
---@param item string
---@return boolean
function Framework.hasItem(src, item)
    return (exports.ox_inventory:GetItemCount(src, item) or 0) > 0
end

---Calls fn(src) when a player uses the item, which stays in the inventory.
---ox_inventory finds the export by this line of the item in its data/items.lua: server = { export = '{{name}}.use' }
---@param item string
---@param fn fun(src: integer)
function Framework.onUse(item, fn)
    if not next(usable) then
        exports('use', function(event, used, holder)
            if event ~= 'usingItem' or not usable[used.name] then return end
            usable[used.name](holder.id)
            return false -- used up nothing
        end)
    end
    usable[item] = fn
end
--@end

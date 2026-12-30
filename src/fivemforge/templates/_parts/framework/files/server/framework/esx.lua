--@if framework=auto
if Framework.name ~= 'esx' then return end

--@else
---@class Framework
Framework = {}

--@end
local ESX = exports.es_extended:getSharedObject()
--@if uses_money=yes|uses_pay=yes|uses_balance=yes
local ACCOUNTS = { cash = 'money', bank = 'bank' }
--@end

---The id a character is saved under, or nil while no character is loaded.
---@param src integer
---@return string?
function Framework.charId(src)
    local player = ESX.GetPlayerFromId(src)
    return player and player.identifier
end
--@if uses_session=yes

---Calls fn(src) after a character was loaded, and for everybody who is playing already when this resource starts.
---@param fn fun(src: integer)
function Framework.onLoad(fn)
    AddEventHandler('esx:playerLoaded', function(src) fn(src) end)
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
    AddEventHandler('esx:playerLogout', function(src) fn(src) end)
    AddEventHandler('playerDropped', function() fn(source) end)
end
--@end
--@if uses_name=yes

---@param src integer
---@return string?
function Framework.charName(src)
    local player = ESX.GetPlayerFromId(src)
    return player and player.getName()
end
--@end
--@if uses_job=yes

---@param src integer
---@return { name: string, label: string, grade: integer, gradeLabel: string, duty: boolean, boss: boolean }?
function Framework.job(src)
    local player = ESX.GetPlayerFromId(src)
    local job = player and player.getJob()
    if not job then return nil end

    return {
        name = job.name,
        label = job.label,
        grade = job.grade,
        gradeLabel = job.grade_label,
        duty = job.onDuty ~= false, -- an es_extended without duty counts as always on duty
        boss = job.grade_name == 'boss',
    }
end

---Calls fn(src, job) after a character was loaded and after its job, grade or duty changed; without a job when it left.
---@param fn fun(src: integer, job: table?)
function Framework.onJobChange(fn)
    local function changed(src) fn(src, Framework.job(src)) end
    AddEventHandler('esx:playerLoaded', changed)
    AddEventHandler('esx:setJob', changed)
    AddEventHandler('esx:playerLogout', function(src) fn(src, nil) end)
end
--@end
--@if uses_duty=yes

---@param src integer
---@param onDuty boolean
function Framework.setDuty(src, onDuty)
    local player = ESX.GetPlayerFromId(src)
    local job = player and player.getJob()
    if job then player.setJob(job.name, job.grade, onDuty) end
end
--@end
--@if uses_count=yes

---How many players with this job are on duty.
---@param jobName string
---@return integer
function Framework.onDuty(jobName)
    local count = 0
    for _, player in ipairs(ESX.GetExtendedPlayers('job', jobName)) do
        if player.job.onDuty ~= false then count = count + 1 end
    end
    return count
end
--@end
--@if uses_staff=yes

---@param jobName string
---@return { grade: integer, label: string }[] grades the lowest one first
function Framework.grades(jobName)
    local job = ESX.GetJobs()[jobName]
    local list = {}
    for grade, info in pairs(job and job.grades or {}) do list[#list + 1] = { grade = tonumber(grade), label = info.label } end
    table.sort(list, function(a, b) return a.grade < b.grade end)
    return list
end

---Everybody with this job, also characters that are not in the city.
---@param jobName string
---@return { id: string, name: string, grade: integer }[]
function Framework.staff(jobName)
    local list = {}
    for _, player in ipairs(ESX.GetExtendedPlayers('job', jobName)) do
        list[#list + 1] = { id = player.identifier, name = player.getName(), grade = player.job.grade }
    end

    local rows = MySQL.query.await('SELECT identifier, firstname, lastname, job_grade FROM users WHERE job = ?', { jobName })
    for _, row in ipairs(rows) do -- the row of an online player is only as new as the last save
        if not ESX.GetPlayerFromIdentifier(row.identifier) then
            list[#list + 1] = { id = row.identifier, name = ('%s %s'):format(row.firstname, row.lastname), grade = row.job_grade }
        end
    end
    return list
end

---Gives a character the job and grade; without a grade it leaves the job. Works while the character is away.
---@param charId string
---@param jobName string
---@param grade integer?
---@return boolean
function Framework.setJob(charId, jobName, grade)
    jobName, grade = grade and jobName or 'unemployed', grade or 0
    if not ESX.DoesJobExist(jobName, grade) then return false end

    local player = ESX.GetPlayerFromIdentifier(charId)
    if player then
        player.setJob(jobName, grade)
        return true
    end
    return MySQL.update.await('UPDATE users SET job = ?, job_grade = ? WHERE identifier = ?', { jobName, grade, charId }) == 1
end
--@end
--@if uses_money=yes

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string
---@return boolean
function Framework.addMoney(src, account, amount, reason)
    local player = ESX.GetPlayerFromId(src)
    return player ~= nil and player.addAccountMoney(ACCOUNTS[account], amount, reason) ~= false
end
--@end
--@if uses_balance=yes

---@param src integer
---@param account 'cash'|'bank'
---@return integer
function Framework.getMoney(src, account)
    local player = ESX.GetPlayerFromId(src)
    return player and player.getAccount(ACCOUNTS[account]).money or 0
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
    local player = DoesPlayerExist(src) and ESX.GetPlayerFromId(src) -- ESX knows a player who left for a moment longer, but has saved him already
    if not player or player.getAccount(ACCOUNTS[account]).money < amount then return false end
    return player.removeAccountMoney(ACCOUNTS[account], amount, reason) ~= false
end
--@end
--@if uses_items=yes

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.canCarry(src, item, count)
    local player = ESX.GetPlayerFromId(src)
    return player ~= nil and player.canCarryItem(item, count) == true
end

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.addItem(src, item, count)
    if not Framework.canCarry(src, item, count) then return false end
    return ESX.GetPlayerFromId(src).addInventoryItem(item, count) ~= false
end
--@end
--@if uses_take=yes

---@param src integer
---@param item string
---@return integer
function Framework.itemCount(src, item)
    local player = ESX.GetPlayerFromId(src)
    local entry = player and player.getInventoryItem(item)
    return entry and entry.count or 0
end

---Takes the items and returns true, or returns false and takes nothing.
---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.removeItem(src, item, count)
    if not DoesPlayerExist(src) or Framework.itemCount(src, item) < count then return false end
    return ESX.GetPlayerFromId(src).removeInventoryItem(item, count) ~= false
end
--@end
--@if uses_known=yes

---Whether the inventory of this server has the item. Ask at the start: then the owner finds a typing error, not a player.
---@param item string
---@return boolean
function Framework.itemKnown(item)
    return ESX.GetItemLabel(item) ~= nil
end
--@end
--@if uses_return=yes

---Puts back what was just taken, when the step after it failed.
---@param src integer
---@param item string
---@param count integer
function Framework.returnItem(src, item, count)
    local player = ESX.GetPlayerFromId(src)
    if player then player.addInventoryItem(item, count) end
end
--@end
--@if uses_usable=yes

---@param src integer
---@param item string
---@return boolean
function Framework.hasItem(src, item)
    local player = ESX.GetPlayerFromId(src)
    local entry = player and player.getInventoryItem(item)
    return entry ~= nil and entry.count > 0
end

---Calls fn(src) when a player uses the item, which stays in the inventory.
---@param item string
---@param fn fun(src: integer)
function Framework.onUse(item, fn)
    ESX.RegisterUsableItem(item, function(src) fn(src) end)
end
--@end

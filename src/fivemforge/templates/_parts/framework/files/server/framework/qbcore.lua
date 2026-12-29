--@if framework=auto
if Framework.name ~= 'qbcore' then return end

--@else
---@class Framework
Framework = {}

--@end
local core = exports['qb-core']
--@if uses_items=yes
local inventory = exports['qb-inventory']
local RESOURCE = GetCurrentResourceName()
--@end

---The id a character is saved under, or nil while no character is loaded.
---@param src integer
---@return string?
function Framework.charId(src)
    local player = core:GetPlayer(src)
    return player and player.PlayerData.citizenid
end
--@if uses_session=yes

---Calls fn(src) after a character was loaded, and for everybody who is playing already when this resource starts.
---@param fn fun(src: integer)
function Framework.onLoad(fn)
    AddEventHandler('QBCore:Server:PlayerLoaded', function(player) fn(player.PlayerData.source) end)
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
    AddEventHandler('QBCore:Server:OnPlayerUnload', function(src) fn(src) end)
    AddEventHandler('playerDropped', function() fn(source) end)
end
--@end
--@if uses_name=yes

---@param src integer
---@return string?
function Framework.charName(src)
    local player = core:GetPlayer(src)
    local info = player and player.PlayerData.charinfo
    return info and ('%s %s'):format(info.firstname, info.lastname)
end
--@end
--@if uses_job=yes

---@param src integer
---@return { name: string, label: string, grade: integer, gradeLabel: string, duty: boolean, boss: boolean }?
function Framework.job(src)
    local player = core:GetPlayer(src)
    local job = player and player.PlayerData.job
    if not job then return nil end

    return {
        name = job.name,
        label = job.label,
        grade = tonumber(job.grade.level),
        gradeLabel = job.grade.name,
        duty = job.onduty == true,
        boss = job.isboss == true,
    }
end

---Calls fn(src, job) after a character was loaded and after its job, grade or duty changed; without a job when it left.
---@param fn fun(src: integer, job: table?)
function Framework.onJobChange(fn)
    local function changed(src) fn(src, Framework.job(src)) end
    AddEventHandler('QBCore:Server:PlayerLoaded', function(player) changed(player.PlayerData.source) end)
    AddEventHandler('QBCore:Server:OnJobUpdate', changed)
    AddEventHandler('QBCore:Server:SetDuty', changed)
    AddEventHandler('QBCore:Server:OnPlayerUnload', function(src) fn(src, nil) end)
end
--@end
--@if uses_duty=yes

---@param src integer
---@param onDuty boolean
function Framework.setDuty(src, onDuty)
    local player = core:GetPlayer(src)
    if not player then return end

    player.Functions.SetJobDuty(onDuty)
    TriggerEvent('QBCore:Server:SetDuty', src, onDuty) -- SetJobDuty itself tells nobody
    TriggerClientEvent('QBCore:Client:SetDuty', src, onDuty)
end
--@end
--@if uses_count=yes

---How many players with this job are on duty.
---@param jobName string
---@return integer
function Framework.onDuty(jobName)
    return core:GetDutyCount(jobName) or 0
end
--@end
--@if uses_staff=yes

---@param jobName string
---@return { grade: integer, label: string }[] grades the lowest one first
function Framework.grades(jobName)
    local job = core:GetShared('Jobs', jobName)
    local list = {}
    for grade, info in pairs(job and job.grades or {}) do list[#list + 1] = { grade = tonumber(grade), label = info.name } end
    table.sort(list, function(a, b) return a.grade < b.grade end)
    return list
end

---Everybody with this job, also characters that are not in the city.
---@param jobName string
---@return { id: string, name: string, grade: integer }[]
function Framework.staff(jobName)
    local list = {}
    local function add(id, info, job)
        if job.name == jobName then
            list[#list + 1] = { id = id, name = ('%s %s'):format(info.firstname, info.lastname), grade = tonumber(job.grade.level) }
        end
    end

    for _, player in pairs(core:GetQBPlayers()) do
        local data = player.PlayerData
        add(data.citizenid, data.charinfo, data.job)
    end
    local rows = MySQL.query.await('SELECT citizenid, charinfo, job FROM players WHERE job LIKE ?', { ('%%"%s"%%'):format(jobName) })
    for _, row in ipairs(rows) do -- the row of an online player is only as new as the last save
        if not core:GetPlayerByCitizenId(row.citizenid) then add(row.citizenid, json.decode(row.charinfo), json.decode(row.job)) end
    end
    return list
end

---Gives a character the job and grade; without a grade it leaves the job. Works while the character is away.
---@param charId string
---@param jobName string
---@param grade integer?
---@return boolean
function Framework.setJob(charId, jobName, grade)
    local player = core:GetPlayerByCitizenId(charId) or core:GetOfflinePlayerByCitizenId(charId)
    if not player or not player.Functions.SetJob(grade and jobName or 'unemployed', grade or 0) then return false end

    player.Functions.Save()
    return true
end
--@end
--@if uses_money=yes

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string
---@return boolean
function Framework.addMoney(src, account, amount, reason)
    local player = core:GetPlayer(src)
    return player ~= nil and player.Functions.AddMoney(account, amount, reason) == true
end
--@end
--@if uses_balance=yes

---@param src integer
---@param account 'cash'|'bank'
---@return integer
function Framework.getMoney(src, account)
    local player = core:GetPlayer(src)
    return player and player.Functions.GetMoney(account) or 0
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
    local player = core:GetPlayer(src)
    if not player or player.Functions.GetMoney(account) < amount then return false end -- qb-core lets the bank go negative
    return player.Functions.RemoveMoney(account, amount, reason) == true
end
--@end
--@if uses_items=yes

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.canCarry(src, item, count)
    return (inventory:CanAddItem(src, item, count)) == true
end

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.addItem(src, item, count)
    return Framework.canCarry(src, item, count) and inventory:AddItem(src, item, count, false, nil, RESOURCE) == true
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
    if Framework.itemCount(src, item) < count then return false end

    local left = count
    while left > 0 do -- RemoveItem takes from one stack only
        local stack = inventory:GetItemByName(src, item)
        local take = stack and math.min(left, stack.amount)
        if not take or not inventory:RemoveItem(src, item, take, stack.slot, RESOURCE) then
            if left < count then inventory:AddItem(src, item, count - left, false, nil, RESOURCE) end
            return false
        end
        left = left - take
    end
    return true
end
--@end
--@if uses_known=yes

---Whether the inventory of this server has the item. Ask at the start: then the owner finds a typing error, not a player.
---@param item string
---@return boolean
function Framework.itemKnown(item)
    return core:GetCoreObject({ 'Shared' }).Shared.Items[item] ~= nil
end
--@end
--@if uses_return=yes

---Puts back what was just taken, when the step after it failed.
---@param src integer
---@param item string
---@param count integer
function Framework.returnItem(src, item, count)
    inventory:AddItem(src, item, count, false, nil, RESOURCE)
end
--@end
--@if uses_usable=yes

---@param src integer
---@param item string
---@return boolean
function Framework.hasItem(src, item)
    return (exports['qb-inventory']:GetItemCount(src, item) or 0) > 0
end

---Calls fn(src) when a player uses the item, which stays in the inventory.
---@param item string
---@param fn fun(src: integer)
function Framework.onUse(item, fn)
    core:CreateUseableItem(item, function(src) fn(src) end)
end
--@end

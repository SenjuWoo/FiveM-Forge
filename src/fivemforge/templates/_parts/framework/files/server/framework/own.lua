-- The core of this server, made with `fivemforge new framework`. For another core change the calls in this file; the rest of the script stays.
---@class Framework
Framework = {}

local core = exports['{{core}}']
--@if uses_items=yes
local inventory = exports.ox_inventory
--@end

---The id a character is saved under, or nil while no character is loaded.
---@param src integer
---@return string?
function Framework.charId(src)
    local id = core:getCharId(src)
    return id and tostring(id)
end
--@if uses_session=yes

---Calls fn(src) after a character was loaded, and for everybody who is playing already when this resource starts.
---@param fn fun(src: integer)
function Framework.onLoad(fn)
    AddEventHandler('{{core}}:characterLoaded', function(src) fn(src) end)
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
    AddEventHandler('{{core}}:characterUnloaded', function(src) fn(src) end)
    AddEventHandler('playerDropped', function() fn(source) end)
end
--@end
--@if uses_name=yes

---@param src integer
---@return string?
function Framework.charName(src)
    local character = core:getCharacter(src)
    return character and character.name
end
--@end
--@if uses_job=yes

---The group of the type job, the one on duty first. Its grades start at 1.
---@param src integer
---@return { name: string, label: string, grade: integer, gradeLabel: string, duty: boolean, boss: boolean }?
function Framework.job(src)
    local name, job
    for key, group in pairs(core:getGroups(src)) do
        if group.type == 'job' and (not job or group.active or not job.active and key < name) then name, job = key, group end
    end
    if not job then return nil end

    return {
        name = name,
        label = job.label,
        grade = job.grade,
        gradeLabel = job.gradeLabel,
        duty = job.active,
        boss = core:hasPermission(src, name, 'withdraw'),
    }
end

---Calls fn(src, job) after a character was loaded and after its job, grade or duty changed; without a job when it left.
---@param fn fun(src: integer, job: table?)
function Framework.onJobChange(fn)
    local function changed(src) fn(src, Framework.job(src)) end
    AddEventHandler('{{core}}:characterLoaded', changed)
    AddEventHandler('{{core}}:groupChanged', changed)
    AddEventHandler('{{core}}:dutyChanged', changed)
    AddEventHandler('{{core}}:characterUnloaded', function(src) fn(src, nil) end)
end
--@end
--@if uses_duty=yes

---@param src integer
---@param onDuty boolean
function Framework.setDuty(src, onDuty)
    local job = Framework.job(src)
    if job then core:setDuty(src, job.name, onDuty) end
end
--@end
--@if uses_count=yes

---How many players with this job are on duty.
---@param jobName string
---@return integer
function Framework.onDuty(jobName)
    return core:countOnDuty(jobName)
end
--@end
--@if uses_staff=yes

---@param jobName string
---@return { grade: integer, label: string }[] grades the lowest one first
function Framework.grades(jobName)
    local group = core:getGroupInfo(jobName)
    local list = {}
    for grade, info in ipairs(group and group.grades or {}) do list[grade] = { grade = grade, label = info.label } end
    return list
end

---Everybody with this job, also characters that are not in the city.
---@param jobName string
---@return { id: string, name: string, grade: integer }[]
function Framework.staff(jobName)
    local list = {}
    for i, member in ipairs(core:getGroupMembers(jobName)) do
        list[i] = { id = tostring(member.charId), name = member.name, grade = member.grade }
    end
    return list
end

---Gives a character the job and grade; without a grade it leaves the job. Works while the character is away.
---@param charId string
---@param jobName string
---@param grade integer?
---@return boolean
function Framework.setJob(charId, jobName, grade)
    return core:setGroup({ charId = tonumber(charId) }, jobName, grade or 0) == true
end
--@end
--@if uses_money=yes

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string
---@return boolean
function Framework.addMoney(src, account, amount, reason)
    return core:addMoney(src, account, amount, reason) == true
end
--@end
--@if uses_balance=yes

---@param src integer
---@param account 'cash'|'bank'
---@return integer
function Framework.getMoney(src, account)
    return core:getMoney(src, account) or 0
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
    return core:removeMoney(src, account, amount, reason) == true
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

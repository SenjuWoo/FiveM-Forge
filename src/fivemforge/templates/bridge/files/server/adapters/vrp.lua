if Bridge.framework ~= 'vrp' then return end

--[[
    vRP in its two big families:
        classic (vRP 1, vRPex)       getUserId, tryPayment, tryGetInventoryItem, one group per rank
        creative (Creative Network)  Passport, PaymentBank, TakeItem, a permission with a level, cash is an item
    This file talks to the proxy event itself, because the forks disagree on how arguments and answers travel.
]]
local RESOURCE <const> = GetCurrentResourceName()

local answersByEvent = (LoadResourceFile('vrp', 'lib/Proxy.lua') or ''):find(':proxy_res', 1, true) ~= nil
local waiting, lastId = {}, 0
local creative ---@type boolean?

AddEventHandler(('vRP:%s:proxy_res'):format(RESOURCE), function(id, values)
    local answer = waiting[id]
    waiting[id] = nil
    if answer then answer:resolve(values) end
end)

---Calls vRP.<name>(...). A function that this vRP does not have gives nil.
---@param name string
---@return any ...
local function vRP(name, ...)
    if GetResourceState('vrp') ~= 'started' then return nil end

    if not answersByEvent then
        local answer = {}
        TriggerEvent('vRP:proxy', name, { ... }, function(values) answer = values end)
        return table.unpack(answer)
    end

    lastId = lastId + 1
    local answer = promise.new()
    waiting[lastId] = answer
    TriggerEvent('vRP:proxy', name, { ... }, RESOURCE, lastId)
    return table.unpack(Citizen.Await(answer))
end

---@return boolean
local function isCreative()
    if creative == nil and GetResourceState('vrp') == 'started' then
        creative = vRP('Passport', 0) ~= nil -- false for an unknown player, nil when there is no such function
    end
    return creative == true
end

---@param src integer
---@return integer?
local function userOf(src) return vRP(isCreative() and 'Passport' or 'getUserId', src) or nil end

function Adapter.charId(src) return userOf(src) end

-- The name of the player: the forks keep the name of the character under different fields.
function Adapter.getName(src) return userOf(src) and GetPlayerName(src) end

AddEventHandler('vRP:playerSpawn', function(user, src) CharacterLoaded(src, user) end) -- classic, also after every death
AddEventHandler('vRP:playerLeave', function(_, src) CharacterUnloaded(src) end)
AddEventHandler('Connect', function(passport, src) CharacterLoaded(src, passport) end) -- creative, one of these two
AddEventHandler('CharacterChosen', function(passport, src) CharacterLoaded(src, passport) end)
AddEventHandler('Disconnect', function(_, src) CharacterUnloaded(src) end)
--@if money=yes|items=yes

local function count(user, item) return vRP(isCreative() and 'ItemAmount' or 'getInventoryItemAmount', user, item) or 0 end

---The give functions answer nothing, so the result is read afterwards.
local function give(user, item, amount)
    local before = count(user, item)
    vRP(isCreative() and 'GenerateItem' or 'giveInventoryItem', user, item, amount, true)
    return count(user, item) == before + amount
end

---Creative takes from one slot only: an amount spread over two slots stays where it is.
local function take(user, item, amount) return vRP(isCreative() and 'TakeItem' or 'tryGetInventoryItem', user, item, amount, true) == true end

local function fits(user, item, amount)
    if isCreative() then return vRP('CheckWeight', user, item, amount) ~= false end
    local free = (vRP('getInventoryMaxWeight', user) or 0) - (vRP('getInventoryWeight', user) or 0)
    return (vRP('getItemWeight', item) or 0) * amount <= free
end
--@end
--@if money=yes

local CASH_ITEM <const> = GetConvar('{{ident}}:vrp_cash', 'dollars') -- creative only; some forks call it dollar

function Adapter.getMoney(src, account)
    local user = userOf(src)
    if not user then return 0 end
    if not isCreative() then return vRP(account == 'cash' and 'getMoney' or 'getBankMoney', user) or 0 end
    if account == 'cash' then return count(user, CASH_ITEM) end

    local person = vRP('Identity', user) -- not GetBank: it takes the player in one fork and the passport in another
    return person and tonumber(person.Bank or person.bank) or 0
end

function Adapter.addMoney(src, account, amount)
    local user = userOf(src)
    if isCreative() and account == 'cash' then return fits(user, CASH_ITEM, amount) and give(user, CASH_ITEM, amount) end

    local before = Adapter.getMoney(src, account)
    if isCreative() then vRP('GiveBank', user, amount) else vRP(account == 'cash' and 'giveMoney' or 'giveBankMoney', user, amount) end
    return Adapter.getMoney(src, account) == before + amount
end

function Adapter.removeMoney(src, account, amount)
    local user = userOf(src)
    if isCreative() then
        if account == 'cash' then return take(user, CASH_ITEM, amount) end
        return vRP('PaymentBank', user, amount) == true
    end
    if account == 'cash' then return vRP('tryPayment', user, amount) == true end

    vRP('setBankMoney', user, Adapter.getMoney(src, 'bank') - amount) -- few forks can pay from the bank alone
    return true
end
--@end
--@if items=yes

function Adapter.itemCount(src, item) return count(userOf(src), item) end

function Adapter.canCarry(src, item, amount) return fits(userOf(src), item, amount) end

function Adapter.addItem(src, item, amount) return give(userOf(src), item, amount) end

function Adapter.removeItem(src, item, amount) return take(userOf(src), item, amount) end

function Adapter.onUse(item)
    print(('^3%s: vRP tells no other resource that an item is used. Add the use to the item list of your vRP.^7'):format(item))
end
--@end
--@if job=yes

function Adapter.getJob(src)
    local user = userOf(src)
    if not user then return nil end

    if not isCreative() then
        local group = vRP('getUserGroupByType', user, 'job')
        if not group or group == '' then return nil end
        return { name = group, label = group, grade = 0, gradeLabel = group, duty = true, boss = false }
    end

    local name = vRP('GetUserType', user, 'Work')
    if not name then return nil end
    local level = math.tointeger(tonumber(vRP('GetUserHierarchy', user, name))) or 0
    return { name = name, label = name, grade = level, gradeLabel = tostring(level), duty = vRP('HasService', user, name) == true, boss = level == 1 }
end

---Classic only, and without a grade: there every rank is a group of its own.
function Adapter.setJob(src, name)
    if isCreative() then return false end
    local user = userOf(src)
    vRP('addUserGroup', user, name)
    return vRP('getUserGroupByType', user, 'job') == name
end

function Adapter.setDuty() end

function Adapter.countOnDuty(name)
    local found = 0
    for _, id in ipairs(GetPlayers()) do
        local job = Adapter.getJob(tonumber(id))
        if job and job.name == name and job.duty then found = found + 1 end
    end
    return found
end

for _, event in ipairs({ 'vRP:playerJoinGroup', 'vRP:playerLeaveGroup' }) do -- creative has no event for this
    AddEventHandler(event, function(user)
        local src = vRP('getUserSource', user)
        if src then JobChanged(src) end
    end)
end
--@end
--@if licences=yes

-- Each fork has a table of its own for licences, or none.
function Adapter.hasLicence() return false end

function Adapter.giveLicence() return false end

function Adapter.takeLicence() return false end
--@end
--@if vehicles=yes

-- Each fork has a table of its own for vehicles.
function Adapter.vehicles() return {} end

function Adapter.plateTaken() return false end

function Adapter.giveVehicle() return false end
--@end
--@if notify=yes

function Adapter.notify(src, message) TriggerClientEvent('{{name}}:client:notify', src, message) end
--@end

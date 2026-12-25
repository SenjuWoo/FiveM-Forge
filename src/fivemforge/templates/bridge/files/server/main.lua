--[[
    What scripts call. Every function takes a server id, returns plain data, and answers nil, 0 or false while no
    character is loaded. A function that takes something returns true only when all of it was taken: reward after that.
]]
---@param src integer
---@return string? charId the id to store in your own tables
function Bridge.charId(src)
    local id = Adapter.charId(src)
    return id and tostring(id)
end

---@param src integer
---@return string? name first and last name of the character
function Bridge.getName(src) return Adapter.getName(src) or nil end
--@if money=yes

local ACCOUNTS = { cash = true, bank = true }
--@end
--@if money=yes

---A whole number from 1 to 2^31-1. Strings, fractions, nan and negatives are refused before a framework sees them.
---@param n any
---@return integer?
local function positive(n)
    n = type(n) == 'number' and math.tointeger(n) or nil
    return n and n > 0 and n <= 2147483647 and n or nil
end
--@else if items=yes

---A whole number from 1 to 2^31-1. Strings, fractions, nan and negatives are refused before a framework sees them.
---@param n any
---@return integer?
local function positive(n)
    n = type(n) == 'number' and math.tointeger(n) or nil
    return n and n > 0 and n <= 2147483647 and n or nil
end
--@end
--@if money=yes

---@param src integer
---@param account 'cash'|'bank'
---@return integer
function Bridge.getMoney(src, account)
    assert(ACCOUNTS[account], "account must be 'cash' or 'bank'")
    return Adapter.getMoney(src, account)
end

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string shown in the framework's money log
---@return boolean
function Bridge.addMoney(src, account, amount, reason)
    assert(ACCOUNTS[account], "account must be 'cash' or 'bank'")
    if not positive(amount) or not Adapter.charId(src) then return false end
    return Adapter.addMoney(src, account, positive(amount), reason)
end

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@param reason string shown in the framework's money log
---@return boolean taken
function Bridge.removeMoney(src, account, amount, reason)
    assert(ACCOUNTS[account], "account must be 'cash' or 'bank'")
    if not positive(amount) or not Adapter.charId(src) then return false end
    if Adapter.getMoney(src, account) < amount then return false end -- QBCore and Qbox let a bank go below zero, ND_Core never looks
    return Adapter.removeMoney(src, account, positive(amount), reason)
end
--@end
--@if items=yes

---@param src integer
---@param item string
---@return integer
function Bridge.itemCount(src, item) return Adapter.charId(src) and Adapter.itemCount(src, item) or 0 end

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Bridge.canCarry(src, item, count)
    if not positive(count) or not Adapter.charId(src) then return false end
    return Adapter.canCarry(src, item, positive(count))
end

---@param src integer
---@param item string
---@param count integer
---@param metadata table? ESX without ox_inventory has none
---@return boolean added all of them, or none
function Bridge.addItem(src, item, count, metadata)
    if not Bridge.canCarry(src, item, count) then return false end
    return Adapter.addItem(src, item, positive(count), metadata)
end

---@param src integer
---@param item string
---@param count integer
---@return boolean taken all of them, or none
function Bridge.removeItem(src, item, count)
    if not positive(count) or Bridge.itemCount(src, item) < count then return false end
    return Adapter.removeItem(src, item, positive(count))
end

---Runs fn when a player uses the item. Taking the item is up to fn.
---@param item string
---@param fn fun(src: integer, slot: integer?, metadata: table?)
function Bridge.onUse(item, fn) Adapter.onUse(item, fn) end
--@end
--@if job=yes

---@class BridgeJob
---@field name string
---@field label string
---@field grade integer starts at 1 on ox_core and ND_Core, at 0 elsewhere
--@if vrp=yes
---                       vRP: 0 on the classic one, which has no grades; on Creative forks 1 is the highest
--@end
---@field gradeLabel string
---@field duty boolean
---@field boss boolean

---@param src integer
---@return BridgeJob?
function Bridge.getJob(src) return Adapter.getJob(src) end

---@param src integer
---@param name string
---@param grade integer
---@return boolean changed false when the job or the grade does not exist
function Bridge.setJob(src, name, grade)
    if not math.tointeger(grade) or not Adapter.charId(src) then return false end
    return Adapter.setJob(src, name, math.tointeger(grade))
end

---@param src integer
---@param onDuty boolean
function Bridge.setDuty(src, onDuty)
    if Adapter.charId(src) then Adapter.setDuty(src, onDuty == true) end
end

---@param name string
---@return integer players with this job who are on duty
function Bridge.countOnDuty(name) return Adapter.countOnDuty(name) end
--@end
--@if licences=yes

---@param src integer
---@param licence string 'driver', 'weapon' or what the framework knows
---@return boolean
function Bridge.hasLicence(src, licence) return Adapter.charId(src) ~= nil and Adapter.hasLicence(src, licence) end

---@param src integer
---@param licence string
---@return boolean given false when the character has it already
function Bridge.giveLicence(src, licence) return Adapter.charId(src) ~= nil and Adapter.giveLicence(src, licence) end

---@param src integer
---@param licence string
---@return boolean taken
function Bridge.takeLicence(src, licence) return Adapter.charId(src) ~= nil and Adapter.takeLicence(src, licence) end
--@end
--@if vehicles=yes

local function trim(plate) return (tostring(plate):upper():gsub('^%s+', ''):gsub('%s+$', '')) end

---@param src integer
---@return { plate: string, model: integer, stored: boolean }[]
function Bridge.vehicles(src)
    local charId = Bridge.charId(src)
    return charId and Adapter.vehicles(charId) or {}
end

---@param src integer
---@param plate string as GetVehicleNumberPlateText returns it
---@return boolean
function Bridge.ownsVehicle(src, plate)
    for _, vehicle in ipairs(Bridge.vehicles(src)) do
        if trim(vehicle.plate) == trim(plate) then return true end
    end
    return false
end

local LETTERS = 'ABCDEFGHJKLMNPQRSTUVWXYZ0123456789'

local function randomPlate()
    local plate = {}
    for i = 1, 8 do
        local at = math.random(#LETTERS)
        plate[i] = LETTERS:sub(at, at)
    end
    return table.concat(plate)
end

---@param src integer the new owner
---@param model string
---@param options { plate: string?, garage: string?, type: string?, props: table? }? without a garage the vehicle counts as out
---@return string|false plate
function Bridge.giveVehicle(src, model, options)
    local charId = Bridge.charId(src)
    if not charId then return false end

    options = options or {}
    local plate = options.plate and trim(options.plate)
    if plate and (#plate > 8 or Adapter.plateTaken(plate)) then return false end
    while not plate do
        plate = randomPlate()
        if Adapter.plateTaken(plate) then plate = nil end
    end

    local vehicle = { model = model, plate = plate, garage = options.garage, type = options.type or 'car', props = options.props or {} }
    return Adapter.giveVehicle(src, charId, vehicle) and plate
end
--@end
--@if notify=yes

---@param src integer
---@param message string
---@param kind 'info'|'success'|'error'|nil
function Bridge.notify(src, message, kind) Adapter.notify(src, message, kind or 'info') end
--@end

--@if vrp=yes
---@return 'esx'|'qb'|'qbx'|'ox'|'nd'|'vrp'|'standalone'
--@else
---@return 'esx'|'qb'|'qbx'|'ox'|'nd'|'standalone'
--@end
function Bridge.getFramework() return Bridge.framework end

for name, fn in pairs(Bridge) do
    if type(fn) == 'function' then exports(name, fn) end
end

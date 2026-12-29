-- Money and goods for a server without a framework: numbers in this resource's own key-value store.
-- Replace the functions if you have an economy; the shop only uses what is in this file.
Framework = {}

local START = { cash = 500, bank = 2500 }

---@param src integer
---@return string?
function Framework.charId(src)
    return GetPlayerIdentifierByType(src, 'license')
end

---@param src integer
---@param account 'cash'|'bank'
---@return integer
function Framework.getMoney(src, account)
    local key = ('money:%s:%s'):format(Framework.charId(src), account)
    return GetResourceKvpString(key) and tonumber(GetResourceKvpString(key)) or START[account]
end

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
local function setMoney(src, account, amount)
    SetResourceKvp(('money:%s:%s'):format(Framework.charId(src), account), tostring(amount))
end

---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@return boolean
function Framework.addMoney(src, account, amount)
    setMoney(src, account, Framework.getMoney(src, account) + amount)
    return true
end

---Takes the money and returns true, or returns false and takes nothing.
---@param src integer
---@param account 'cash'|'bank'
---@param amount integer
---@return boolean
function Framework.removeMoney(src, account, amount)
    local have = Framework.getMoney(src, account)
    if have < amount then return false end

    setMoney(src, account, have - amount)
    return true
end

---@return boolean
function Framework.canCarry()
    return true
end

---@param src integer
---@param item string
---@return integer
local function itemCount(src, item)
    return GetResourceKvpInt(('item:%s:%s'):format(Framework.charId(src), item))
end

---@param src integer
---@param item string
---@param count integer
---@return boolean
function Framework.addItem(src, item, count)
    SetResourceKvpInt(('item:%s:%s'):format(Framework.charId(src), item), itemCount(src, item) + count)
    return true
end

---How many of an item a player has bought: exports['{{name}}']:itemCount(src, 'bread')
exports('itemCount', itemCount)

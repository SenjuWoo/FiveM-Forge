---@param job string
---@return table? account
local function society(job)
    local found
    TriggerEvent('esx_addonaccount:getSharedAccount', ('society_%s'):format(job), function(account) found = account end)
    return found
end

---@type BridgeScript[]
local balances = {
    { 'Renewed-Banking', function(job) return exports['Renewed-Banking']:getAccountMoney(job) end },
    { 'qb-banking', function(job) return exports['qb-banking']:GetAccount(job) and exports['qb-banking']:GetAccountBalance(job) end },
    { 'esx_addonaccount', builtin = true, function(job)
        local account = society(job)
        return account and account.money
    end },
}

---@type BridgeScript[]
local deposits = {
    { 'Renewed-Banking', function(job, amount) return exports['Renewed-Banking']:addAccountMoney(job, amount) end },
    { 'qb-banking', function(job, amount, reason) return exports['qb-banking']:AddMoney(job, amount, reason) end },
    { 'esx_addonaccount', builtin = true, function(job, amount)
        local account = society(job)
        return account and account.addMoney(amount) ~= false -- older versions answer nothing
    end },
}

---@type BridgeScript[]
local withdrawals = {
    { 'Renewed-Banking', function(job, amount) return exports['Renewed-Banking']:removeAccountMoney(job, amount) end },
    { 'qb-banking', function(job, amount, reason) return exports['qb-banking']:RemoveMoney(job, amount, reason) end },
    { 'esx_addonaccount', builtin = true, function(job, amount)
        local account = society(job)
        return account and account.removeMoney(amount) ~= false
    end },
}

---@param n any
---@return integer? amount a whole number from 1 to 2^31-1
local function positive(n)
    n = type(n) == 'number' and math.tointeger(n) or nil
    return n and n > 0 and n <= 2147483647 and n or nil
end

---@param job string name of the job, like 'police'
---@return integer? balance nil without a banking script or without that account
function Bridge.societyBalance(job)
    local _, money = Bridge.call('banking', balances, job)
    return tonumber(money)
end

---@param job string
---@param amount integer
---@param reason string for the history, where the script keeps one
---@return boolean paid
function Bridge.societyAdd(job, amount, reason)
    if not positive(amount) then return false end
    local done, answer = Bridge.call('banking', deposits, job, positive(amount), reason)
    return done and answer ~= nil and answer ~= false
end

---Takes the whole amount and answers true, or takes nothing.
---@param job string
---@param amount integer
---@param reason string
---@return boolean taken
function Bridge.societyTake(job, amount, reason)
    -- qb-banking and older versions of esx_addonaccount go below zero without a word
    if not positive(amount) or (Bridge.societyBalance(job) or 0) < amount then return false end
    local done, answer = Bridge.call('banking', withdrawals, job, positive(amount), reason)
    return done and answer ~= nil and answer ~= false
end

-- The company account. Every change is one SQL statement, so two changes at the same time cannot overwrite each other.
Account = {}

MySQL.ready(function()
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_accounts (
            job VARCHAR(50) NOT NULL PRIMARY KEY,
            balance BIGINT UNSIGNED NOT NULL DEFAULT 0
        )
    ]])
    MySQL.insert.await('INSERT IGNORE INTO {{ident}}_accounts (job) VALUES (?)', { Config.Job })
end)

---@return integer
function Account.balance()
    return MySQL.scalar.await('SELECT balance FROM {{ident}}_accounts WHERE job = ?', { Config.Job }) or 0
end

---@param amount integer
---@return boolean
function Account.add(amount)
    return MySQL.update.await('UPDATE {{ident}}_accounts SET balance = balance + ? WHERE job = ?', { amount, Config.Job }) == 1
end

---Takes the money and returns true, or returns false and takes nothing.
---@param amount integer
---@return boolean
function Account.take(amount)
    return MySQL.update.await('UPDATE {{ident}}_accounts SET balance = balance - ? WHERE job = ? AND balance >= ?', { amount, Config.Job, amount }) == 1
end

-- For other scripts, for example a shop that pays its income in: exports['{{name}}']:addMoney(500)
exports('getBalance', Account.balance)
exports('addMoney', function(amount)
    amount = Guard.int(amount, 1, 2 ^ 31)
    return amount ~= nil and Account.add(amount)
end)
exports('takeMoney', function(amount)
    amount = Guard.int(amount, 1, 2 ^ 31)
    return amount ~= nil and Account.take(amount)
end)

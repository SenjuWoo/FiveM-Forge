--[[
    The database decides, memory follows after the commit. The guard against debt and double spending is in the UPDATE
    itself; the lock per account keeps the copy in memory in order. Nothing here reads a balance and writes it back.

    With ox_inventory the cash of a character in the game is the item `money`, called a pocket below. The cash account
    then holds only what arrived while the character was away; the next login puts that into the inventory.
]]
Money = {}

local TAKE = 'UPDATE {{ident}}_accounts SET balance = balance - ? WHERE id = ? AND balance >= ?'
local GIVE = 'UPDATE {{ident}}_accounts SET balance = balance + ? WHERE id = ?'
local LOG = 'INSERT IGNORE INTO {{ident}}_ledger (request_id, from_id, to_id, amount, reason, resource) VALUES (?, ?, ?, ?, ?, ?)'

local groups = {} ---@type table<string, { id: integer, balance: integer }>
local pocketReason = {} ---@type table<integer, string> why the item is about to move
local inventory = exports.ox_inventory
local moving = lib.hook:new('transfer', function() return true end)

local function hasInventory() return GetResourceState('ox_inventory') == 'started' end

---@param n any
---@return integer? amount whole and positive; nil for everything else, also for a number in a string and nan
local function whole(n)
    n = type(n) == 'number' and math.tointeger(n) or nil
    return n and n > 0 and n <= 2147483647 and n or nil
end

local function accountsOf(charId)
    return MySQL.query.await('SELECT id, kind, balance FROM {{ident}}_accounts WHERE character_id = ?', { charId })
end

---Reads the accounts while no transfer touches them.
---@param character table
---@param done function from here on every transfer finds the character
function Money.load(character, done)
    local rows, missing = accountsOf(character.id), table.clone(Config.StartMoney)
    for _, row in ipairs(rows) do missing[row.kind] = nil end
    if next(missing) then -- an account that came into the config later: it starts empty
        for kind in pairs(missing) do MySQL.insert.await('INSERT IGNORE INTO {{ident}}_accounts (character_id, kind) VALUES (?, ?)', { character.id, kind }) end
        rows = accountsOf(character.id)
    end

    local keys = {}
    for i, row in ipairs(rows) do keys[i] = 'account:' .. row.id end

    local ok = Locked(keys, function()
        character.accounts = {}
        for _, row in ipairs(accountsOf(character.id)) do
            character.accounts[row.kind] = { id = row.id, balance = row.balance }
        end
        done()
        return true
    end)
    assert(ok, 'the accounts could not be read')
end

---@param name string
function Money.openGroup(name)
    if groups[name] then return end
    Locked({ 'group:' .. name }, function()
        MySQL.update.await("INSERT IGNORE INTO {{ident}}_accounts (group_name, kind) VALUES (?, 'bank')", { name })
        groups[name] = MySQL.single.await("SELECT id, balance FROM {{ident}}_accounts WHERE group_name = ? AND kind = 'bank'", { name })
    end)
end

---@param character table
---@param kind string
---@return integer
function Money.balance(character, kind)
    if kind == 'cash' and character.source and hasInventory() then return inventory:GetItemCount(character.source, 'money') or 0 end
    return character.accounts[kind].balance
end

---@param name string
---@return integer?
function Money.groupBalance(name) return groups[name] and groups[name].balance end

---@alias MoneySide { character: integer?, account: string?, group: string? }

---Finds the account of one side, and the pocket when the money is an item.
---@param side MoneySide
local function resolve(side)
    if side.group then
        if Groups.hasAccount(side.group) then Money.openGroup(side.group) end
        return groups[side.group] and { id = groups[side.group].id, group = side.group, kind = 'bank' }
    end

    local character = Session.byId(side.character)
    if character then
        local account = character.accounts[side.account]
        local pocket = side.account == 'cash' and character.source and hasInventory() and character.source or nil
        return account and { id = account.id, character = side.character, kind = side.account, pocket = pocket }
    end

    local id = MySQL.scalar.await('SELECT id FROM {{ident}}_accounts WHERE character_id = ? AND kind = ?', { side.character, side.account })
    return id and { id = id, character = side.character, kind = side.account }
end

---@param method 'AddItem'|'RemoveItem'
---@return boolean
local function moveItem(method, src, amount, reason)
    pocketReason[src] = reason
    local ok = inventory[method](inventory, src, 'money', amount)
    pocketReason[src] = nil
    return ok == true
end

---The row in the ledger and the balances: all of it or nothing.
local function commit(from, to, amount, reason, requestId, resource)
    local problem = 'error'
    local ok, done = pcall(MySQL.startTransaction, function(query)
        if query(LOG, { requestId, from and from.id, to and to.id, amount, reason, resource }).affectedRows ~= 1 then
            problem = 'duplicate_request'
            return false
        end
        if from and not from.pocket and query(TAKE, { amount, from.id, amount }).affectedRows ~= 1 then
            problem = 'insufficient_balance'
            return false
        end
        if to and not to.pocket then query(GIVE, { amount, to.id }) end
        return true
    end)
    if ok and done then return true end
    return false, problem
end

local function announce(character, kind, balance, delta, reason)
    TriggerEvent('{{name}}:moneyChanged', character.source, kind, balance, delta, reason)
    TriggerClientEvent('{{name}}:client:money', character.source, kind, balance, delta, reason) -- the last two are for a HUD. forge: ignore EVENT-ARGS
end

---Memory follows, and whoever shows the money hears about it.
local function changed(side, delta, reason)
    if side.group then
        local account = groups[side.group]
        account.balance = account.balance + delta
        TriggerEvent('{{name}}:groupMoneyChanged', side.group, account.balance, delta, reason)
        return
    end

    local character = not side.pocket and Session.byId(side.character)
    if not character then return end -- a pocket reports its own changes, see below

    local account = character.accounts[side.kind]
    account.balance = account.balance + delta
    if character.source then announce(character, side.kind, account.balance, delta, reason) end
end

AddEventHandler('{{name}}:pocketChanged', function(src, count)
    local character = Session.character(src)
    local account = character and character.accounts.cash
    if not account or account.pocket == count then return end

    local delta = count - (account.pocket or count)
    account.pocket = count
    announce(character, 'cash', count, delta, pocketReason[src] or 'inventory')
end)

---Moves money. Without `from` it is new money, without `to` it leaves the game; the ledger knows about all of it.
---@param from MoneySide?
---@param to MoneySide?
---@param amount integer
---@param reason string
---@param requestId string? a second transfer with the same id is refused
---@param resource string who asked for it
---@return boolean ok
---@return string? reason
function Money.transfer(from, to, amount, reason, requestId, resource)
    amount, reason = whole(amount), reason:sub(1, 100)
    if not amount then return false, 'invalid_amount' end

    local source, target
    local found, problem = Locked({}, function() -- without a key: only to catch a database that is away
        source, target = from and resolve(from), to and resolve(to)
        return true
    end)
    if not found then return false, problem end
    if from and not source or to and not target or source and target and source.id == target.id then return false, 'unknown_account' end

    local hook <close> = moving:dispatch({ from = source, to = target, amount = amount, reason = reason, resource = resource })
    if not hook.ok then return false, 'refused' end

    local keys = {}
    if source then keys[#keys + 1] = 'account:' .. source.id end
    if target then keys[#keys + 1] = 'account:' .. target.id end

    local ok, why = Locked(keys, function()
        if target and target.pocket and not inventory:CanCarryItem(target.pocket, 'money', amount) then return false, 'no_space' end
        if source and source.pocket and not moveItem('RemoveItem', source.pocket, amount, reason) then return false, 'insufficient_balance' end

        local done, reasonWhy = commit(source, target, amount, reason, requestId, resource)
        if not done then
            if source and source.pocket then moveItem('AddItem', source.pocket, amount, reason) end
            return false, reasonWhy
        end

        if target and target.pocket and not moveItem('AddItem', target.pocket, amount, reason) then -- the player left just now
            MySQL.update.await(GIVE, { amount, target.id })
        end
        if source then changed(source, -amount, reason) end
        if target then changed(target, amount, reason) end
        return true
    end)
    hook.ok = ok
    return ok, why
end

---Puts the cash that arrived while the character was away into the inventory. The folder for ox_inventory asks for it.
---@param src integer
function Money.fillPocket(src)
    local character = Session.character(src)
    local account = character and character.accounts.cash
    if not account or not hasInventory() then return end

    Locked({ 'account:' .. account.id }, function()
        local amount = account.balance
        if amount == 0 or not inventory:CanCarryItem(src, 'money', amount) then return end
        if MySQL.update.await(TAKE, { amount, account.id, amount }) ~= 1 then return end

        account.balance = 0
        if not moveItem('AddItem', src, amount, 'arrived while away') then
            MySQL.update.await(GIVE, { amount, account.id })
            account.balance = amount
        end
    end)
end

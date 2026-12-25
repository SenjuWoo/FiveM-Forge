-- One account per person, found by any strong identifier it ever used.
Accounts = {}

-- One of these alone says who somebody is. A licence can change since June 2026, the Cfx.re account stays. Discord and Steam can
-- be shared, so they are remembered but find nobody.
local STRONG <const> = { 'license2', 'license', 'fivem' }
local KINDS <const> = { license = '^%x+$', license2 = '^%x+$', fivem = '^%d+$', discord = '^%d+$', steam = '^%x+$' }

local arriving = {} ---@type table<integer, integer> temporary id -> account, until playerJoining
local online = {} ---@type table<integer, integer> server id -> account

---@param ids table<string, string>
---@return table<string, integer> accounts by identifier
local function ownersOf(ids)
    local list, owners = {}, {}
    for _, id in pairs(ids) do list[#list + 1] = id end
    if #list == 0 then return owners end
    for _, row in ipairs(MySQL.query.await('SELECT identifier, account_id FROM {{ident}}_identifiers WHERE identifier IN (?)', { list })) do
        owners[row.identifier] = row.account_id
    end
    return owners
end

---@param ids table<string, string>
---@param owners table<string, integer>
---@return integer? account
---@return string? kind of the identifier that found it
local function strongest(ids, owners)
    for _, kind in ipairs(STRONG) do
        local account = ids[kind] and owners[ids[kind]]
        if account then return account, kind end
    end
end

---The account of a player, made on the first visit. New identifiers are added; one that belongs to somebody else stays there.
---@param name string
---@param ids table<string, string>
---@return integer account
---@return boolean relinked true when only the Cfx.re account was known: the licence is new
function Accounts.resolve(name, ids)
    local owners = ownersOf(ids)
    local account, kind = strongest(ids, owners)
    local made = not account
    account = account or MySQL.insert.await('INSERT INTO {{ident}}_accounts (name) VALUES (?)', { name })

    for _, id in pairs(ids) do
        if owners[id] then
            MySQL.update.await('UPDATE {{ident}}_identifiers SET last_seen = CURRENT_TIMESTAMP WHERE identifier = ?', { id })
        else
            MySQL.insert.await('INSERT IGNORE INTO {{ident}}_identifiers (identifier, account_id) VALUES (?, ?)', { id, account })
        end
    end
    if made then
        -- The same person twice at the same moment: the first row of the identifier decides, the empty account goes.
        local first = strongest(ids, ownersOf(ids))
        if first ~= account then
            MySQL.update.await('DELETE FROM {{ident}}_accounts WHERE id = ?', { account })
            account = first
        end
    else
        MySQL.update.await('UPDATE {{ident}}_accounts SET name = ? WHERE id = ?', { name, account })
    end
    return account, kind == 'fivem'
end

---What staff types: a server id, account:12, or an identifier such as discord:123.
---@param text string
---@return integer? account
---@return integer? src when that person is online
function Accounts.parse(text)
    local src = math.tointeger(tonumber(text))
    if src then return online[src], online[src] and src end

    local account = math.tointeger(tonumber(text:match('^account:(%d+)$')))
    if account then
        account = MySQL.scalar.await('SELECT id FROM {{ident}}_accounts WHERE id = ?', { account })
    elseif Accounts.isIdentifier(text) then
        account = MySQL.scalar.await('SELECT account_id FROM {{ident}}_identifiers WHERE identifier = ?', { text })
    end
    return account, account and Accounts.sourceOf(account)
end

---@param text string
---@return boolean
function Accounts.isIdentifier(text)
    local kind, value = text:match('^(%w+):(.+)$')
    return KINDS[kind] ~= nil and #text <= 80 and value:find(KINDS[kind]) ~= nil
end

---Moves everything of one account to another, for a person who came back with new identifiers.
---@param from integer is gone afterwards
---@param to integer
---@return boolean
function Accounts.merge(from, to)
    local ok = MySQL.transaction.await({
        { query = 'UPDATE {{ident}}_identifiers SET account_id = ? WHERE account_id = ?', values = { to, from } },
        { query = 'UPDATE {{ident}}_bans SET account_id = ? WHERE account_id = ?', values = { to, from } },
--@if access=list
        { query = 'UPDATE IGNORE {{ident}}_whitelist SET entry = ? WHERE entry = ?', values = { 'account:' .. to, 'account:' .. from } },
--@end
        { query = 'DELETE FROM {{ident}}_accounts WHERE id = ?', values = { from } },
    })
    if not ok then return false end
    for src, account in pairs(online) do
        if account == from then online[src] = to end
    end
    return true
end

---@param src integer
---@return integer? account
function Accounts.of(src) return online[src] end

---@param account integer
---@return integer? src
function Accounts.sourceOf(account)
    for src, owner in pairs(online) do
        if owner == account then return src end
    end
end

---@param account integer
---@return string name
---@return string[] identifiers
function Accounts.describe(account)
    local ids = {}
    for i, row in ipairs(MySQL.query.await('SELECT identifier FROM {{ident}}_identifiers WHERE account_id = ? ORDER BY last_seen DESC', { account })) do
        ids[i] = row.identifier
    end
    return MySQL.scalar.await('SELECT name FROM {{ident}}_accounts WHERE id = ?', { account }), ids
end

Gate.add('account', function(player)
    Database.await()
    local relinked
    player.account, relinked = Accounts.resolve(player.name, player.ids)
    arriving[player.src] = player.account
    if relinked and (player.ids.license2 or player.ids.license) then
        print(('^3%s: account:%d (%s) came back with a new licence. A framework that saves by licence sees a new person.^7')
            :format(GetCurrentResourceName(), player.account, player.name))
    end
end)

AddEventHandler('playerJoining', function(oldId)
    local old = tonumber(oldId)
    online[source] = arriving[old]
    arriving[old] = nil
end)

AddEventHandler('playerDropped', function()
    local src = source
    Wait(0) -- other handlers of this event still ask whose account it was
    online[src] = nil
end)

-- This resource was restarted while people play.
CreateThread(function()
    Database.await()
    for _, src in ipairs(GetPlayers()) do
        src = tonumber(src) --[[@as integer]]
        local ids = Gate.identifiers(src)
        online[src] = strongest(ids, ownersOf(ids))
    end
end)

exports('getAccount', Accounts.of)

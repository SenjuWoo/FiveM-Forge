-- Only people on the list come in. An entry is an account or an identifier, so somebody can be added before the first visit.
Whitelist = {}

---@param entry string account:12 or an identifier
---@param by string
---@return boolean added false when it was there already
function Whitelist.add(entry, by)
    return MySQL.update.await('INSERT IGNORE INTO {{ident}}_whitelist (entry, added_by) VALUES (?, LEFT(?, 60))', { entry, by }) == 1
end

---Takes out an account with every entry that let it in.
---@param entry string
---@param account integer?
---@return integer removed
function Whitelist.remove(entry, account)
    return MySQL.update.await([[
        DELETE FROM {{ident}}_whitelist
        WHERE entry IN (?, ?) OR entry IN (SELECT identifier FROM {{ident}}_identifiers WHERE account_id = ?)
    ]], { entry, 'account:' .. (account or 0), account or 0 })
end

---@param account integer
---@return boolean
function Whitelist.has(account)
    -- An identifier counts for the account that showed it first: a Discord two friends share lets in one of them.
    return MySQL.scalar.await([[
        SELECT 1 FROM {{ident}}_whitelist w LEFT JOIN {{ident}}_identifiers i ON i.identifier = w.entry
        WHERE w.entry = ? OR i.account_id = ? LIMIT 1
    ]], { 'account:' .. account, account }) ~= nil
end

Gate.add('whitelist', function(player)
    if player.staff or Whitelist.has(player.account) then return nil end
    return Gate.withContact(locale('not_invited', 'account:' .. player.account))
end)

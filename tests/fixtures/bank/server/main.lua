function Open(owner, kind)
  return MySQL.insert.await('INSERT INTO bank_accounts (owner, kind) VALUES (?, ?)', { owner, kind or 'personal' })
end

function Deposit(id, amount)
  return MySQL.transaction.await({
    { 'UPDATE bank_accounts SET balance = balance + ? WHERE id = ?', { amount, id } },
    { 'INSERT INTO bank_log (account, amount, at) VALUES (?, ?, UNIX_TIMESTAMP())', { id, amount } },
  })
end

local KINDS = { personal = true, shared = true } -- the enum of bank_accounts.kind

lib.callback.register('bank:open', function(source, kind)
  if not KINDS[kind] then return false end
  local owner = GetPlayerIdentifierByType(source, 'license')
  return Open(owner:sub(1, 20), kind)
end)

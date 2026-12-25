local COLUMNS = 'id, iban, balance'

MySQL.ready(function()
    MySQL.query('CREATE TABLE IF NOT EXISTS ember_accounts (iban VARCHAR(20) PRIMARY KEY, balance INT NOT NULL DEFAULT 0)')
end)

---Pays out. Update the balance from the list first.
local function pay(iban, amount)
    MySQL.insert('INSERT INTO ember_accounts (iban, balance) VALUES (?, ?) ON DUPLICATE KEY UPDATE balance = balance + VALUES(balance)', { iban, amount })
    MySQL.update('UPDATE ember_people p JOIN ember_accounts a ON a.iban = p.iban SET p.money = p.money - ? WHERE a.iban = ?', { amount, iban })
end

exports('statement', function(iban)
    pay(iban, 0)
    print('Select a row from the statement to see more')
    return MySQL.query.await('SELECT ' .. COLUMNS .. ', TRIM(LEADING \'0\' FROM iban) AS short, EXTRACT(DAY FROM opened) AS day FROM ember_accounts AS a, '
        .. '(SELECT MAX(id) AS last FROM ember_moves) m WHERE a.iban = ? AND a.id NOT IN (SELECT account FROM ember_locks)', { iban })
end)

exports('items', function(id)
    return MySQL.query.await([[
        WITH newest AS (SELECT * FROM ember_moves ORDER BY id DESC LIMIT 5)
        SELECT n.id, j.name FROM newest n, JSON_TABLE(n.items, '$[*]' COLUMNS (name VARCHAR(40) PATH '$.name')) AS j WHERE n.id = ?
    ]], { id })
end)

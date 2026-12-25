MySQL.ready(function()
    MySQL.query('CREATE TABLE IF NOT EXISTS ember_accounts (iban VARCHAR(34) PRIMARY KEY, owner INT)')
end)

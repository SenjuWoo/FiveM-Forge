---
title: The database in a script
summary: oxmysql calls and what they return, tables of your own, changing tables later, money and counters without duplicates, transactions, a database that is away
group: frameworks
keywords: oxmysql, mysql.query, mysql.update, mysql.scalar, prepare, transaction, starttransaction, migration, create table, add a column, save data, persist, insert, affected rows, sql injection, json column
runs: yes
---
```lua
-- fxmanifest.lua
server_script '@oxmysql/lib/MySQL.lua' -- above your own server files
dependency 'oxmysql'
```

Installing a database, importing files, the connection string: `fivemforge guide database-server`.

| Call | Returns |
|---|---|
| `MySQL.query.await(sql, params)` | list of rows, empty when there are none |
| `MySQL.single.await` | one row or nil |
| `MySQL.scalar.await` | first value of the first row, or nil |
| `MySQL.insert.await` | the new id |
| `MySQL.update.await` | number of rows the WHERE found |
| `MySQL.prepare.await(sql, { { a, b }, { c, d } })` | runs one statement for many rows |
| `MySQL.transaction.await({ { query = sql, values = params } })` | true, or false when nothing was changed |

- Values go in as `?`, never with `..`. Too many values raise an error; a nil in the middle becomes NULL.
- `query`, `single` and `scalar` give `TINYINT(1)` as true or false; `prepare` gives 1 or 0. Dates come as milliseconds. `SUM()` and `DECIMAL` come as text: `tonumber` them.
- `.await` waits, so copy `source` into a local before it, and look again afterwards whether the player is still there.
- `mysql-async` and `ghmattimysql` are old names; oxmysql answers for both. `:name` and `@name` still work, `?` is current.

## A table of your own

```lua
-- server
MySQL.ready(function()
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS myscript_highscores (
            citizenid VARCHAR(60) NOT NULL PRIMARY KEY,
            points INT UNSIGNED NOT NULL DEFAULT 0,
            settings LONGTEXT NULL,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            KEY idx_points (points)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
    ]])
end)

local function addPoints(charId, n)
    MySQL.update.await('INSERT INTO myscript_highscores (citizenid, points) VALUES (?, ?) ON DUPLICATE KEY UPDATE points = points + VALUES(points)', { charId, n })
end

local function best()
    return MySQL.query.await('SELECT citizenid, points FROM myscript_highscores ORDER BY points DESC LIMIT 10')
end

exports('addPoints', addPoints)
exports('best', best)
```

- Key by the character id of the framework: `identifier`, `citizenid`, `charId`. Never by server id, never by name.
- What you search, sort or guard is a column of its own. What only the script reads may be JSON in a `LONGTEXT` column.
- Prefix the table with the name of the script. Leave the framework's tables alone, except through its exports.
- Load at login into a Lua table, change it there, write it at logout and every few minutes. Money, items and ownership are written at once.
- Delete a player's rows with the character: Qbox has the list `characterDataTables`; ESX, QBCore and ox_core need a foreign key with `ON DELETE CASCADE`, of the same type and collation as the column it points to.

`fivemforge db check <file.sql>` runs a file twice in the simulator and in MariaDB and names line and error.

## Changing a table later

People update your script, and `CREATE TABLE IF NOT EXISTS` does nothing for them. Number the changes, one statement each, and remember which ones ran:

```lua
-- server
local CHANGES = {
    { id = '001_notes', sql = 'CREATE TABLE IF NOT EXISTS myscript_notes (id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY, owner VARCHAR(60) NOT NULL)' },
    { id = '002_text', sql = 'ALTER TABLE myscript_notes ADD COLUMN IF NOT EXISTS body TEXT NULL' },
}

MySQL.ready(function()
    MySQL.query.await('CREATE TABLE IF NOT EXISTS myscript_changes (id VARCHAR(100) NOT NULL PRIMARY KEY, ran_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)')

    for _, change in ipairs(CHANGES) do
        if not MySQL.scalar.await('SELECT 1 FROM myscript_changes WHERE id = ?', { change.id }) then
            MySQL.query.await(change.sql)
            MySQL.insert.await('INSERT INTO myscript_changes (id) VALUES (?)', { change.id })
        end
    end
end)
```

Never edit an entry that has shipped: add the next one. `CREATE` and `ALTER` cannot be rolled back, so each statement must survive a second run. `ADD COLUMN IF NOT EXISTS` is MariaDB; for MySQL 8 look into `information_schema.COLUMNS` first. Add first and remove later: a new column that may be NULL, filled in batches, then the new code, and the old column goes in a later release. For more than a handful, `fivemforge recipe migrations` keeps them in numbered files, goes on after a crash and notices an edited one: `fivemforge guide migrations`.

## Never read, compare and write

Two requests at the same time both read 100, both take 100. Let one statement decide:

```lua
-- server
local function take(accountId, amount)
    return MySQL.update.await('UPDATE myscript_accounts SET balance = balance - ? WHERE id = ? AND balance >= ?', { amount, accountId, amount }) == 1
end

local function claim(charId, reward) -- PRIMARY KEY (citizenid, reward): the second claim inserts nothing
    return MySQL.update.await('INSERT IGNORE INTO myscript_claims (citizenid, reward) VALUES (?, ?)', { charId, reward }) == 1
end

exports('take', take)
exports('claim', claim)
```

Take a car out of the garage, use a code once, sell a house: the same pattern, one row changed or refuse.

`update` counts the rows the WHERE found, also when the new value equals the old one. The condition belongs into the WHERE.

## Several statements that belong together

```lua
-- server
local function transfer(from, to, amount)
    return MySQL.startTransaction(function(query)
        local taken = query('UPDATE myscript_accounts SET balance = balance - ? WHERE id = ? AND balance >= ?', { amount, from, amount })
        if taken.affectedRows ~= 1 then return false end -- false undoes everything

        local given = query('UPDATE myscript_accounts SET balance = balance + ? WHERE id = ?', { amount, to })
        return given.affectedRows == 1
    end)
end

exports('transfer', transfer)
```

- It answers true or false. An error inside is printed and undone, not thrown. Never put `pcall` around a query inside: the statements before it would be saved.
- Only queries inside: a `Wait` or a callback to a client keeps the rows locked, and after 30 seconds everything is undone.
- A plain `SELECT` may show an old value there. Put the condition into the `UPDATE`, or read with `SELECT ... FOR UPDATE`.
- Lock accounts in a fixed order, lowest id first, when two transfers can cross.
- Keep a ledger row in the same transaction; it answers every later question about missing money.

## When the database is away

A failed `.await` raises an error, so the lines below it do not run. That is right for a purchase. For saves use `pcall`, keep the data and try again. Never answer a failed load with an empty character: the next save would overwrite the real one.

Test it: in a spec `sim:database(false)` makes every query fail, `sim:database(true, 400)` makes answers slow, `sim:sql('SELECT ...')` reads the tables.

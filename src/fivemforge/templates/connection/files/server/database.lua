Database = {}

local WAIT <const> = 10000 -- ms a player waits for a database that is still starting
local ready = false

MySQL.ready(function()
    -- An account is a person. Everything belongs to its number, because identifiers change.
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_accounts (
            id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(60) NOT NULL,
--@if access=discord
            role_seen_at TIMESTAMP NULL,
--@end
--@if rules=yes
            rules_version SMALLINT UNSIGNED NOT NULL DEFAULT 0,
--@end
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
    ]])
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_identifiers (
            identifier VARCHAR(80) NOT NULL PRIMARY KEY,
            account_id INT UNSIGNED NOT NULL,
            first_seen TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_seen TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            KEY idx_account (account_id)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
    ]])
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_bans (
            id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
            account_id INT UNSIGNED NOT NULL,
            reason VARCHAR(200) NOT NULL,
            banned_by VARCHAR(60) NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP NULL COMMENT 'NULL = never',
            lifted_at TIMESTAMP NULL,
            KEY idx_account (account_id)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
    ]])
    -- Hardware tokens of banned people only. Nobody else's are stored.
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_ban_tokens (
            ban_id INT UNSIGNED NOT NULL,
            token VARCHAR(100) NOT NULL,
            PRIMARY KEY (ban_id, token),
            KEY idx_token (token)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
    ]])
--@if access=list
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_whitelist (
            entry VARCHAR(80) NOT NULL PRIMARY KEY COMMENT 'account:<number> or an identifier',
            added_by VARCHAR(60) NOT NULL,
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
    ]])
--@end
    ready = true
end)

---Waits for the tables and raises an error when they do not come, which the gate turns into a refusal.
function Database.await()
    local stop = GetGameTimer() + WAIT
    while not ready do
        if GetGameTimer() > stop then error('the database is not ready', 0) end
        Wait(100)
    end
end

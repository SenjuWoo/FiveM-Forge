-- rows of the table replace the values of shared/config.lua
CreateThread(function()
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS `ember_settings` (
            `name` VARCHAR(64) NOT NULL, -- FROM the_file
            `value` LONGTEXT NOT NULL,
            `updated` TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            PRIMARY KEY (`name`)
        )
    ]])
    local rows = {}
    for _, row in ipairs(MySQL.query.await('SELECT name, value FROM ember_settings')) do rows[row.name] = json.decode(row.value) end
    for name, value in pairs(Config) do
        if rows[name] == nil then
            MySQL.insert('INSERT INTO ember_settings (name, value) VALUES (?, ?)', { name, json.encode(value) })
        else
            Config[name] = rows[name]
        end
    end
end)

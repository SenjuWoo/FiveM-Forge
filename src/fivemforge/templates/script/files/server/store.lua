-- When a character can use a point again, as a Unix time in seconds.
Store = {}

--@if database=yes
MySQL.ready(function()
    MySQL.query.await([[
        CREATE TABLE IF NOT EXISTS {{ident}}_cooldowns (
            owner VARCHAR(64) NOT NULL,
            point VARCHAR(32) NOT NULL,
            next_at BIGINT NOT NULL,
            PRIMARY KEY (owner, point)
        )
    ]])
    MySQL.update.await('DELETE FROM {{ident}}_cooldowns WHERE next_at < ?', { os.time() })
end)

---@param owner string
---@param point string
---@return integer
function Store.nextAt(owner, point)
    return MySQL.scalar.await('SELECT next_at FROM {{ident}}_cooldowns WHERE owner = ? AND point = ?', { owner, point }) or 0
end

---@param owner string
---@param point string
---@param at integer
function Store.setNextAt(owner, point, at)
    MySQL.query.await('INSERT INTO {{ident}}_cooldowns (owner, point, next_at) VALUES (?, ?, ?) ON DUPLICATE KEY UPDATE next_at = VALUES(next_at)', { owner, point, at })
end
--@if example=full

---@param owner string
function Store.clear(owner)
    MySQL.update.await('DELETE FROM {{ident}}_cooldowns WHERE owner = ?', { owner })
end
--@end
--@else
-- The key-value store of this resource survives restarts of the resource and of the server.

---@param owner string
---@param point string
---@return integer
function Store.nextAt(owner, point)
    return GetResourceKvpInt(('%s:%s'):format(owner, point))
end

---@param owner string
---@param point string
---@param at integer
function Store.setNextAt(owner, point, at)
    SetResourceKvpInt(('%s:%s'):format(owner, point), at)
end
--@if example=full

---@param owner string
function Store.clear(owner)
    for point in pairs(Config.Points) do
        DeleteResourceKvp(('%s:%s'):format(owner, point))
    end
end
--@end
--@end

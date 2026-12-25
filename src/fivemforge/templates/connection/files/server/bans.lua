-- A ban belongs to an account. It holds for everybody who shows one of its identifiers, a Discord or Steam included, and for the PC.
Bans = {}

local ACTIVE <const> = 'b.lifted_at IS NULL AND (b.expires_at IS NULL OR b.expires_at > CURRENT_TIMESTAMP)'
local LONGEST <const> = 5 * 365 * 86400 -- seconds; a longer ban has no end

---@class Ban
---@field id integer
---@field reason string
---@field expires integer? Unix time, nil = never

---@param src integer
---@return string[]
local function tokensOf(src)
    local tokens = {}
    for i = 0, GetNumPlayerTokens(src) - 1 do tokens[#tokens + 1] = GetPlayerToken(src, i) end
    return tokens
end

---@param ban integer
---@param src integer
local function rememberTokens(ban, src)
    for _, token in ipairs(tokensOf(src)) do
        MySQL.insert.await('INSERT IGNORE INTO {{ident}}_ban_tokens (ban_id, token) VALUES (?, ?)', { ban, token })
    end
end

---@param ban Ban
---@return string
local function text(ban)
    local ends = ban.expires and locale('banned_until', os.date('!%Y-%m-%d %H:%M', ban.expires)) or locale('banned_forever')
    return Gate.withContact(('%s\n%s\n%s'):format(ends, locale('ban_reason', ban.reason), locale('ban_number', ban.id)))
end

---@param player Connection
---@return Ban?
local function find(player)
    local list = {}
    for _, id in pairs(player.ids) do list[#list + 1] = id end
    local ban = MySQL.single.await(([[
        SELECT b.id, b.reason, UNIX_TIMESTAMP(b.expires_at) AS expires
        FROM {{ident}}_bans b JOIN {{ident}}_identifiers i ON i.account_id = b.account_id
        WHERE i.identifier IN (?) AND %s
        ORDER BY b.expires_at IS NULL DESC, b.expires_at DESC LIMIT 1
    ]]):format(ACTIVE), { list })
    if ban then
        rememberTokens(ban.id, player.src) -- of somebody who was offline when the ban was given
        return ban
    end

    local tokens = tokensOf(player.src)
    if #tokens < Config.TokenMatches then return nil end
    return MySQL.single.await(([[
        SELECT b.id, b.reason, UNIX_TIMESTAMP(b.expires_at) AS expires
        FROM {{ident}}_bans b JOIN {{ident}}_ban_tokens t ON t.ban_id = b.id
        WHERE t.token IN (?) AND %s
        GROUP BY b.id HAVING COUNT(*) >= ? LIMIT 1
    ]]):format(ACTIVE), { tokens, Config.TokenMatches })
end

Gate.add('ban', function(player)
    local ban = find(player)
    return ban and text(ban)
end)

---@param account integer
---@param seconds integer? nil = without an end
---@param reason string
---@param by string who gives it
---@param src integer? the banned person when online
---@return integer? id
function Bans.add(account, seconds, reason, by, src)
    if seconds and seconds > LONGEST then seconds = nil end
    local id = MySQL.insert.await([[
        INSERT INTO {{ident}}_bans (account_id, reason, banned_by, expires_at)
        VALUES (?, LEFT(?, 200), LEFT(?, 60), DATE_ADD(CURRENT_TIMESTAMP, INTERVAL ? SECOND))
    ]], { account, reason, by, seconds })
    if not id then return nil end

    local refusal = text({ id = id, reason = reason, expires = seconds and os.time() + seconds or nil })
    Gate.turnAway(account, refusal)
    if src then
        rememberTokens(id, src)
        DropPlayer(src, refusal)
    end
    return id
end

---@param id integer
---@return boolean lifted false when there is no such ban, or it is over
function Bans.lift(id)
    return MySQL.update.await('UPDATE {{ident}}_bans b SET b.lifted_at = CURRENT_TIMESTAMP WHERE b.id = ? AND ' .. ACTIVE, { id }) == 1
end

---@param account integer
---@return Ban[] the active ones
function Bans.of(account)
    return MySQL.query.await('SELECT b.id, b.reason, UNIX_TIMESTAMP(b.expires_at) AS expires FROM {{ident}}_bans b WHERE b.account_id = ? AND ' .. ACTIVE,
        { account })
end

-- For an anticheat or another staff menu: exports['{{name}}']:ban(source, 'reason', 7 * 86400)
exports('ban', function(src, reason, seconds)
    local account = Accounts.of(src)
    if not account or type(reason) ~= 'string' then return nil end
    return Bans.add(account, math.tointeger(tonumber(seconds)), reason, GetInvokingResource() or 'console', src)
end)

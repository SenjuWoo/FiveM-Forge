-- Only people with one of Config.Discord.Roles come in. Discord sends the roles; when it does not answer, a role seen lately still counts.
local RESOURCE <const> = GetCurrentResourceName()
local API <const> = 'https://discord.com/api/v10'
local TOKEN <const> = GetConvar(RESOURCE .. ':bot_token', '')
local GUILD <const> = GetConvar(RESOURCE .. ':guild', '')
local TIMEOUT <const> = 4000 -- ms for one answer
local CACHE <const> = 300 -- seconds an answer is used again, for people who connect several times in a row

local WHY <const> = { [0] = 'no answer', [401] = 'the token is wrong', [403] = 'the bot may not read the members of this server', [429] = 'too many requests' }
local known = {} ---@type table<string, { roles: table<string, true>, at: integer }>

---@param url string
---@return integer status 0 without an answer
---@return string? body
---@return string? problem what Discord wrote when it refused
local function get(url)
    local answer, over = promise.new(), false
    local function finish(...)
        if over then return end
        over = true
        answer:resolve(table.pack(...))
    end
    PerformHttpRequest(url, function(status, body, _, problem) finish(status, body, problem) end, 'GET', '', { Authorization = 'Bot ' .. TOKEN })
    SetTimeout(TIMEOUT, function() finish(0) end)
    return table.unpack(Citizen.Await(answer) --[[@as table]])
end

---The roles of a person on your Discord. This is the only function that talks to Discord: to use another bot or a resource that
---already knows the roles, replace what is inside.
---@param id string without `discord:`
---@return table<string, true>? roles empty for somebody who is not a member, nil when Discord did not answer
---@return string? problem
local function rolesOf(id)
    local status, body, problem
    for _ = 1, 2 do
        status, body, problem = get(('%s/guilds/%s/members/%s'):format(API, GUILD, id))
        if status ~= 429 then break end
        Wait(math.min(3000, math.ceil((tonumber((problem or ''):match('"retry_after"%s*:%s*([%d%.]+)')) or 1) * 1000)))
    end
    if status == 404 then return {} end
    if status ~= 200 then return nil, WHY[status] or tostring(status) end

    local roles = {}
    for _, role in ipairs(json.decode(body).roles) do roles[role] = true end
    return roles
end

---@param roles table<string, true>
---@return boolean
local function member(roles)
    for _, role in ipairs(Config.Discord.Roles) do
        if roles[role] then return true end
    end
    return false
end

Gate.add('whitelist', function(player, ui)
    local id = player.ids.discord and player.ids.discord:match('^discord:(%d+)$')
    if not id then return not player.staff and Gate.withContact(locale('need_discord')) or nil end

    local entry = known[id]
    if not entry or os.time() - entry.at > CACHE then
        ui.say(locale('asking_discord'))
        local roles, problem = rolesOf(id)
        if not roles then print(('^3%s: Discord did not tell the roles of %s: %s^7'):format(RESOURCE, player.name, problem)) end
        entry = roles and { roles = roles, at = os.time() }
        known[id] = entry
    end

    player.roles = entry and entry.roles or {}
    if player.staff then return nil end
    if entry then
        if not member(entry.roles) then return Gate.withContact(locale('no_role')) end
        MySQL.update.await('UPDATE {{ident}}_accounts SET role_seen_at = CURRENT_TIMESTAMP WHERE id = ?', { player.account })
        return nil
    end

    local trusted = MySQL.scalar.await('SELECT 1 FROM {{ident}}_accounts WHERE id = ? AND role_seen_at > DATE_SUB(CURRENT_TIMESTAMP, INTERVAL ? HOUR)',
        { player.account, Config.Discord.Trust })
    if not trusted then return Gate.withContact(locale('discord_down')) end
end)

CreateThread(function() -- answers nobody needs any more
    while true do
        Wait(CACHE * 1000)
        for id, entry in pairs(known) do
            if os.time() - entry.at > CACHE then known[id] = nil end
        end
    end
end)

if TOKEN == '' or GUILD == '' then
    print(('^1%s: set %s:bot_token and %s:guild in server.cfg. Until then only people with the ACE %s.staff come in.^7')
        :format(RESOURCE, RESOURCE, RESOURCE, RESOURCE))
end

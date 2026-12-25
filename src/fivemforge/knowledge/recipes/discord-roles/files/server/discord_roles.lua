-- Gives a player the ACE groups that belong to its Discord roles while it is on the server.
--   Which role gives which group: the convar {{name}}:roles, JSON like {"111222333": "group.police"}
--   Ask for a right with IsPlayerAceAllowed(src, 'police.armoury'); server.cfg gives that right to the group.
--   DiscordRoles.sync(src) reads the roles again, for example after somebody was promoted.
--   DiscordRoles.of('111222333') gives the role ids of a person, also before it is on the server.
DiscordRoles = {}

local RESOURCE <const> = GetCurrentResourceName()
local API <const> = 'https://discord.com/api/v10'
local TOKEN <const> = GetConvar(RESOURCE .. ':bot_token', '')
local GUILD <const> = GetConvar(RESOURCE .. ':guild', '')
local KEEP <const> = 300 -- seconds an answer is used again: a reconnect or a restart of the script asks nobody twice

local groups = {} ---@type table<string, string> role id -> ACE group
local known = {} ---@type table<string, { roles: string[], at: integer }>
local granted = {} ---@type table<integer, table<string, true>>
local on = TOKEN ~= '' and GUILD ~= ''
local busy, freeAt = false, 0

---@param headers table<string, any>
---@param name string in lower case, as Discord sends them
---@return string?
local function header(headers, name)
    for key, value in pairs(headers) do
        if key:lower() == name then return type(value) == 'table' and value[1] or value end
    end
end

---One request at a time, and none before Discord allows the next: two hundred players after a restart do not end in a ban.
---@param discordId string
---@return integer status
---@return string? answer
local function ask(discordId)
    while busy do Wait(50) end
    busy = true

    local status, body, headers, problem
    for _ = 1, 3 do
        Wait(math.max(0, freeAt - GetGameTimer()))
        status, body, headers, problem = PerformHttpRequestAwait(('%s/guilds/%s/members/%s'):format(API, GUILD, discordId), 'GET', '',
            { Authorization = 'Bot ' .. TOKEN })
        local pause = 0
        if status == 429 then
            pause = tonumber((problem or ''):match('"retry_after"%s*:%s*([%d%.]+)')) or 2
        elseif header(headers or {}, 'x-ratelimit-remaining') == '0' then
            pause = tonumber(header(headers, 'x-ratelimit-reset-after')) or 1
        end
        freeAt = GetGameTimer() + math.ceil(pause * 1000)
        if status ~= 429 then break end
    end

    busy = false
    return status, body or problem -- for a status of 400 and above the answer is only in the text of the error
end

---The role ids of a person on your Discord; an empty list for somebody who is not there.
---@param discordId string the number behind discord:
---@param fresh boolean? do not take an answer of the last minutes
---@return string[]? roles nil when nobody knows: Discord does not answer and never did for this person
function DiscordRoles.of(discordId, fresh)
    local last = known[discordId]
    if not on or last and not fresh and os.time() - last.at < KEEP then return last and last.roles end

    local status, answer = ask(discordId)
    local roles
    if status == 200 then
        roles = json.decode(answer).roles
    elseif status == 404 and not answer:find('"code"%s*:%s*10004') then -- 10004 is an unknown guild, everything else an unknown person
        roles = {}
    else
        if status == 401 or status == 403 or status == 404 then
            on = false -- ten thousand refused requests in ten minutes block the address of the server
            local why = status == 401 and 'the bot token is wrong' or 'the guild id is wrong, or the bot is not on that Discord'
            print(('^1%s: %s (%d). Discord roles are off until the next start.^7'):format(RESOURCE, why, status))
        else
            print(('^3%s: Discord did not answer (%d), roles stay as they were^7'):format(RESOURCE, status))
        end
        return last and last.roles
    end
    known[discordId] = { roles = roles, at = os.time() }
    return roles
end

---@param src integer
---@param wanted table<string, true>
local function setGroups(src, wanted)
    local have = granted[src] or {}
    for group in pairs(wanted) do
        if not have[group] then ExecuteCommand(('add_principal player.%d %s'):format(src, group)) end
    end
    for group in pairs(have) do
        if not wanted[group] then ExecuteCommand(('remove_principal player.%d %s'):format(src, group)) end
    end
    granted[src] = next(wanted) and wanted or nil
end

---@param src integer
---@param fresh boolean?
local function give(src, fresh)
    local id = GetPlayerIdentifierByType(src, 'discord')
    local roles = id and DiscordRoles.of(id:sub(#'discord:' + 1), fresh)
    if not roles or GetPlayerIdentifierByType(src, 'discord') ~= id then return end -- left while we waited; the next player may get the same number

    local wanted = {}
    for _, role in ipairs(roles) do
        if groups[role] then wanted[groups[role]] = true end
    end
    setGroups(src, wanted)
end

---@param src integer
function DiscordRoles.sync(src) give(src, true) end

if not on then
    return print(('^3%s: %s:bot_token or %s:guild is not set, Discord roles are off^7'):format(RESOURCE, RESOURCE, RESOURCE))
end

local ok, list = pcall(json.decode, GetConvar(RESOURCE .. ':roles', '{}'))
if ok and type(list) == 'table' then groups = list else print(('^1%s: %s:roles is not valid JSON, nobody gets a group^7'):format(RESOURCE, RESOURCE)) end

for _, command in ipairs({ 'add_principal', 'remove_principal' }) do
    if not IsPrincipalAceAllowed('resource.' .. RESOURCE, 'command.' .. command) then
        print(('^1%s: server.cfg needs: add_ace resource.%s command.%s allow^7'):format(RESOURCE, RESOURCE, command))
    end
end

AddEventHandler('playerJoining', function() give(source) end)
AddEventHandler('playerDropped', function() setGroups(source, {}) end)
AddEventHandler('onResourceStop', function(resource)
    if resource ~= RESOURCE then return end
    for src in pairs(granted) do setGroups(src, {}) end
end)

for _, src in ipairs(GetPlayers()) do
    CreateThread(function() give(tonumber(src)) end)
end

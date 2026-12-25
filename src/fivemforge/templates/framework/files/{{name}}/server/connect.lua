Users = {}

local known = {} ---@type table<string, integer> identifiers in one text -> user id
local connecting = lib.hook:new('connecting', function() return true end)

---What may lead to an account, the best first. The Rockstar licence of some players changes, their Cfx.re account
---stays. Discord and Steam can be shared or changed, so they find nobody.
---@param src integer
---@return string[] list empty without a licence
local function identifiers(src)
    local list = { GetPlayerIdentifierByType(src, 'license2') }
    list[#list + 1] = GetPlayerIdentifierByType(src, 'license')
    if #list > 0 then list[#list + 1] = GetPlayerIdentifierByType(src, 'fivem') end
    return list
end

---@param src integer
---@return integer? userId nil without a licence identifier or without a database
function Users.id(src)
    local list = identifiers(src)
    if #list == 0 then return nil end

    local key = table.concat(list, ' ')
    if not known[key] then known[key] = Locked({ table.unpack(list) }, Db.user, list) or nil end
    return known[key]
end

---For a player who came back with a new licence and without the Cfx.re account: the new account becomes part of the
---old one, with all characters. The player has to join again.
---@param src integer
---@param identifier string one the player had before
---@return boolean ok
---@return string? reason
function Users.link(src, identifier)
    local from, to = Users.id(src), Locked({}, Db.userOf, identifier)
    if not from or not to then return false, 'not_found' end
    if from == to then return false, 'same_account' end
    if not Locked({ 'user:' .. from, 'user:' .. to }, Db.mergeUsers, from, to) then return false, 'error' end

    known = {}
    DropPlayer(src, locale('linked'))
    return true
end

AddEventHandler('playerConnecting', function(playerName, _, deferrals)
    local src = source -- a temporary id; the real one comes with playerJoining
    deferrals.defer()
    Wait(0)
    deferrals.update(locale('connecting'))

    local deadline = GetGameTimer() + 15000
    while not Ready and GetGameTimer() < deadline do Wait(100) end
    if not Ready or Session.closed then return deferrals.done(locale('not_ready')) end
    if #identifiers(src) == 0 then return deferrals.done(locale('no_license')) end

    -- A ban list or a whitelist refuses here: lib.registerHook('{{name}}:connecting', function(player) return false end)
    local hook <close> = connecting:dispatch({ source = src, name = playerName, identifiers = GetPlayerIdentifiers(src) })
    if not hook.ok then return deferrals.done(locale('refused')) end

    hook.ok = Users.id(src) ~= nil
    if hook.ok then deferrals.done() else deferrals.done(locale('not_ready')) end
end)

AddEventHandler('playerJoining', function()
    local src = source
    local userId = Users.id(src)
    if userId then Session.open(src, userId) else DropPlayer(src, locale('not_ready')) end
end)

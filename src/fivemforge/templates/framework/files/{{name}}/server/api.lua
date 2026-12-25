--[[
    The public API: everything another resource may use, and nothing else. lib/init.lua has the types and the comfort.

    A call with a wrong kind of argument is a bug in the calling script and raises an error. A normal refusal returns
    false and a fixed reason: not_loaded, invalid_amount, insufficient_balance, unknown_account, duplicate_request,
    no_space, refused (by a hook), error (the database; the console has the details).
]]
local function fail(name, index, expected, value)
    error(('%s: argument %d must be %s, %s gave %s'):format(name, index, expected, GetInvokingResource() or 'the core', type(value)), 0)
end

local function isId(value) return type(value) == 'number' and math.tointeger(value) ~= nil end

local CHECKS = {
    player = { isId, 'a server id' },
    id = { isId, 'an id' },
    character = { function(v) return isId(v) or type(v) == 'table' and isId(v.charId) end, 'a server id or { charId = number }' },
    owner = { function(v) return type(v) == 'table' and (isId(v.charId) or type(v.group) == 'string') end, '{ charId = number } or { group = name }' },
    string = { function(v) return type(v) == 'string' end, 'a string' },
    ['string?'] = { function(v) return v == nil or type(v) == 'string' end, 'a string or nothing' },
    number = { function(v) return type(v) == 'number' end, 'a number' },
    boolean = { function(v) return type(v) == 'boolean' end, 'true or false' },
    table = { function(v) return type(v) == 'table' end, 'a table' },
    ['table?'] = { function(v) return v == nil or type(v) == 'table' end, 'a table or nothing' },
    account = { function(v) return Config.StartMoney[v] ~= nil end, 'an account from Config.StartMoney' },
    side = {
        function(v) return v == nil or type(v) == 'table' and (type(v.group) == 'string' or (isId(v.player) or isId(v.charId)) and Config.StartMoney[v.account] ~= nil) end,
        '{ player or charId, account }, { group } or nothing',
    },
    coords = { function(v) return type(v) == 'vector4' end, 'a vector4' },
    any = { function() return true end, '' },
}

local function public(name, kinds, fn)
    exports(name, function(...)
        for i, kind in ipairs(kinds) do
            local value = (select(i, ...))
            if not CHECKS[kind][1](value) then fail(name, i, CHECKS[kind][2], value) end
        end
        return fn(...)
    end)
end

---The same for functions about a character in the game: fn gets the character instead of the server id.
local function forCharacter(name, kinds, missing, fn)
    public(name, { 'player', table.unpack(kinds) }, function(src, ...)
        local character = Session.character(src)
        if not character then return missing, 'not_loaded' end
        return fn(character, ...)
    end)
end

---@param target integer|{ charId: integer }
local function charIdOf(target)
    if type(target) == 'table' then return target.charId end
    local character = Session.character(target)
    return character and character.id
end

local function side(value)
    if not value or value.group then return value end
    return { character = value.charId or charIdOf(value.player) or 0, account = value.account }
end

-- ---- characters

public('getCharacter', { 'player' }, function(src)
    local character = Session.character(src)
    if not character then return nil end

    local copy = Characters.describe(character)
    copy.charId, copy.source = character.id, src
    return copy
end)

public('getCharId', { 'player' }, function(src) return charIdOf(src) end)

public('getPlayer', { 'id' }, function(charId)
    local character = Session.byId(charId)
    return character and character.source
end)

public('getPlayers', {}, function()
    local list = {}
    for src in pairs(Session.all()) do list[#list + 1] = src end
    table.sort(list)
    return list
end)

public('logout', { 'player' }, Session.logout)

-- ---- money

forCharacter('getMoney', { 'account' }, 0, Money.balance)

forCharacter('addMoney', { 'account', 'number', 'string', 'string?' }, false, function(character, account, amount, reason, requestId)
    return Money.transfer(nil, { character = character.id, account = account }, amount, reason, requestId, GetInvokingResource() or '{{name}}')
end)

forCharacter('removeMoney', { 'account', 'number', 'string', 'string?' }, false, function(character, account, amount, reason, requestId)
    return Money.transfer({ character = character.id, account = account }, nil, amount, reason, requestId, GetInvokingResource() or '{{name}}')
end)

public('transfer', { 'side', 'side', 'number', 'string', 'string?' }, function(from, to, amount, reason, requestId)
    if not from and not to then return false, 'unknown_account' end
    return Money.transfer(side(from), side(to), amount, reason, requestId, GetInvokingResource() or '{{name}}')
end)

public('getGroupMoney', { 'string' }, Money.groupBalance)

-- ---- groups

public('registerGroup', { 'string', 'table' }, Groups.register)

forCharacter('getGroup', { 'string' }, nil, function(character, name) return Groups.of(character)[name] end)

forCharacter('getGroups', {}, {}, Groups.of)

public('getGroupInfo', { 'string' }, Groups.info)
public('getGroupMembers', { 'string' }, Db.members)

public('setGroup', { 'character', 'string', 'number' }, function(target, name, grade)
    local charId = charIdOf(target)
    if not charId then return false, 'not_loaded' end
    return Groups.set(charId, name, math.tointeger(grade) or -1)
end)

forCharacter('setDuty', { 'string', 'boolean' }, false, Groups.setActive)

forCharacter('hasPermission', { 'string', 'string' }, false, Groups.hasPermission)

public('countOnDuty', { 'string' }, Groups.countActive)

-- ---- metadata and statuses

forCharacter('getMetadata', { 'string' }, nil, function(character, key) return character.metadata[key] end)

forCharacter('setMetadata', { 'string', 'any' }, false, function(character, key, value)
    Characters.setMetadata(character, key, value)
    return true
end)

forCharacter('getStatus', { 'string' }, nil, function(character, name) return character.statuses[name] end)

forCharacter('setStatus', { 'string', 'number' }, false, Statuses.set)

forCharacter('addStatus', { 'string', 'number' }, false, function(character, name, change)
    return Statuses.set(character, name, (character.statuses[name] or 0) + change)
end)

-- ---- vehicles

public('createVehicle', { 'owner', 'string', 'table' }, function(owner, model, options)
    if type(options.garage) ~= 'string' then fail('createVehicle', 3, 'a table with a garage', options.garage) end
    return Vehicles.create(owner, model, options)
end)
public('getVehicle', { 'id' }, Vehicles.get)
public('getVehicles', { 'owner' }, Vehicles.of)
public('getVehicleId', { 'id' }, Vehicles.idOf)
public('spawnVehicle', { 'id', 'coords' }, Vehicles.spawn)
public('storeVehicle', { 'id', 'string', 'table?' }, Vehicles.store)
public('setVehicleOwner', { 'id', 'owner' }, Vehicles.setOwner)
public('setVehicleGarage', { 'id', 'string' }, Vehicles.setGarage)
public('deleteVehicle', { 'id' }, Vehicles.delete)

-- ---- for the folder in ox_inventory

public('fillPocket', { 'player' }, Money.fillPocket)

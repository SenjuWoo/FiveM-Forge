-- The server decides everything: a client only says which point it means.
--@if example=full

local searching = {} ---@type table<integer, { point: string, doneAt: integer }>
--@end
--@if framework=standalone

---@param src integer
---@return string?
local function ownerOf(src)
    return GetPlayerIdentifierByType(src, 'license')
end
--@end

---@param src integer
---@param pointId any what the client sent
---@return string? owner nil when this player cannot use this point right now
local function checkedOwner(src, pointId)
    local point = type(pointId) == 'string' and Config.Points[pointId]
    if not point or not Guard.near(src, point.coords, Config.Distance + 1.5) then return nil end
--@if framework=standalone
    return ownerOf(src)
--@else
    return Framework.charId(src)
--@end
end

--@if framework=standalone
---@param src integer
local function giveReward(src)
    local ped = GetPlayerPed(src)
    if ped == 0 then return end

    GiveWeaponToPed(ped, joaat(Config.Reward.weapon), 1, false, true)
    SetPedArmour(ped, Config.Reward.armour)
end
--@else
---@param src integer
---@return boolean
local function hasRoom(src)
    for _, item in ipairs(Config.Reward.items) do
        if not Framework.canCarry(src, item.name, item.count) then return false end
    end
    return true
end

---@param src integer
local function giveReward(src)
    for _, item in ipairs(Config.Reward.items) do
        if not Framework.addItem(src, item.name, item.count) then
            print(('^3No room for %d x %s of player %d^7'):format(item.count, item.name, src))
        end
    end
    Framework.addMoney(src, 'cash', Config.Reward.cash, '{{name}}')
end
--@end

---Gives the reward once per cooldown.
---@param src integer
---@param owner string
---@param pointId string
---@return string? result a key in locales/, nil when the same request is already running
---@return integer? minutes
local function claim(src, owner, pointId)
    local _, result, minutes = Guard.exclusive('claim:' .. owner, function()
        local left = Store.nextAt(owner, pointId) - os.time()
        if left > 0 then return 'cooldown', math.ceil(left / 60) end
--@if framework!=standalone
        if not hasRoom(src) then return 'no_room' end
--@end

        Store.setNextAt(owner, pointId, os.time() + Config.Cooldown * 60) -- first, so a crash can never pay twice
        giveReward(src)
--@if example=full
        TriggerEvent('{{name}}:claimed', src, pointId)
--@end
        return 'claimed'
    end)
    return result, minutes
end

--@if example=minimal
---@param src integer
---@param pointId any
---@return string? result
---@return integer? minutes
local function use(src, pointId)
    if not Guard.allow(src, 'use', 1, 3) then return nil end

    local owner = checkedOwner(src, pointId)
    if owner then return claim(src, owner, pointId) end
end

--@if ui=ox
lib.callback.register('{{name}}:use', use)
--@else
RegisterNetEvent('{{name}}:use', function(pointId)
    local src = source
    local result, minutes = use(src, pointId)
    if result then TriggerClientEvent('{{name}}:result', src, result, minutes) end
end)
--@end
--@else
---@param src integer
---@param pointId any
---@return string? result 'search' when the search has started, else a key in locales/
---@return integer? value seconds of the search, or minutes to wait
local function start(src, pointId)
    if not Guard.allow(src, 'start', 1, 3) then return nil end

    local owner = checkedOwner(src, pointId)
    if not owner then return nil end

    local left = Store.nextAt(owner, pointId) - os.time()
    if left > 0 then return 'cooldown', math.ceil(left / 60) end

    searching[src] = { point = pointId, doneAt = GetGameTimer() + Config.SearchTime * 1000 }
    return 'search', Config.SearchTime
end

---@param src integer
---@return string? result
---@return integer? minutes
local function finish(src)
    local search = searching[src]
    searching[src] = nil
    if not search or GetGameTimer() < search.doneAt then return nil end

    local owner = checkedOwner(src, search.point)
    if owner then return claim(src, owner, search.point) end
end

--@if ui=ox
lib.callback.register('{{name}}:start', start)
lib.callback.register('{{name}}:finish', finish)
--@else
RegisterNetEvent('{{name}}:start', function(pointId)
    local src = source
    local result, value = start(src, pointId)
    if result then TriggerClientEvent('{{name}}:result', src, result, value) end
end)

RegisterNetEvent('{{name}}:finish', function()
    local src = source
    local result, minutes = finish(src)
    if result then TriggerClientEvent('{{name}}:result', src, result, minutes) end
end)
--@end

RegisterNetEvent('{{name}}:cancel', function()
    searching[source] = nil
end)

AddEventHandler('playerDropped', function()
    searching[source] = nil
end)

---@param by integer the player who asked, 0 for the console
---@param target integer
local function reset(by, target)
--@if framework=standalone
    local owner = ownerOf(target)
--@else
    local owner = Framework.charId(target)
--@end
    if not owner then return end

    Store.clear(owner)
    print(('%s reset the cooldowns of %s'):format(by == 0 and 'The console' or GetPlayerName(by), GetPlayerName(target)))
--@if ui=ox
    if by > 0 then TriggerClientEvent('ox_lib:notify', by, { description = locale('reset_done'), type = 'success' }) end
--@else
    if by > 0 then TriggerClientEvent('{{name}}:result', by, 'reset_done') end
--@end
end

--@if ui=ox
lib.addCommand('{{ident}}_reset', {
    help = locale('reset_help'),
    params = { { name = 'player', type = 'playerId', help = locale('reset_player') } },
    restricted = 'group.admin',
}, function(src, args) reset(src, args.player) end)
--@else
-- Restricted: `add_ace group.admin command allow` or `add_ace group.admin command.{{ident}}_reset allow` permits it.
RegisterCommand('{{ident}}_reset', function(src, args)
    local target = tonumber(args[1])
    if target and DoesPlayerExist(target) then
        reset(src, target)
    else
        print('usage: {{ident}}_reset <player id>')
    end
end, true)
--@end

---Seconds until a player can use a point again, 0 when it is free: exports['{{name}}']:cooldownLeft(src, 'airport')
exports('cooldownLeft', function(src, pointId)
--@if framework=standalone
    local owner = ownerOf(src)
--@else
    local owner = Framework.charId(src)
--@end
    return owner and math.max(0, Store.nextAt(owner, pointId) - os.time()) or 0
end)
--@end

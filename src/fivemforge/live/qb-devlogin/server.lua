-- QBCore keeps a player outside until a character resource logs them in. This one takes the first character of the
-- player's licence, or creates one. Remove it when qb-multicharacter is installed.

if GetResourceState('qb-multicharacter') ~= 'missing' then
    print('^3qb-multicharacter is installed: qb-devlogin does nothing^7')
    return
end

local QBCore = exports['qb-core']:GetCoreObject({ 'Functions', 'Commands', 'Player' })
local busy = {}

local NEW = {
    cid = 1,
    charinfo = { cid = 1, firstname = 'Dev', lastname = 'Player', birthdate = '2000-01-01', gender = 0, nationality = 'USA' },
}

RegisterNetEvent('qb-devlogin:server:ready', function()
    local src = source
    if busy[src] or QBCore.Functions.GetPlayer(src) then return end
    busy[src] = true

    local license = QBCore.Functions.GetIdentifier(src, 'license')
    local citizenid = license and MySQL.scalar.await('SELECT citizenid FROM players WHERE license = ? ORDER BY cid LIMIT 1', { license })
    local ok = license and QBCore.Player.Login(src, citizenid or false, not citizenid and NEW or nil)
    busy[src] = nil
    if not ok then
        print(('^1qb-devlogin: %s could not be logged in^7'):format(GetPlayerName(src) or src))
        return
    end

    QBCore.Commands.Refresh(src)
    local position = QBCore.Functions.GetPlayer(src).PlayerData.position
    TriggerClientEvent('qb-devlogin:client:spawn', src, { x = position.x, y = position.y, z = position.z, heading = position.w or 0.0 })
end)

AddEventHandler('playerDropped', function()
    busy[source] = nil
end)

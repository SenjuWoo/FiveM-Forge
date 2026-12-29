-- The state of every door lives in GlobalState: clients follow it, also those who join later.
local REACH <const> = 1.5 -- metres more than the client shows, for players who move
local PAUSE <const> = 500 -- ms between two tries of one player

local lastTry = {} ---@type table<integer, integer>
local changes = {} ---@type table<string, integer> counts the changes of a door, so an old timer does not lock it

---@param id string
---@param locked boolean
local function setDoor(id, locked)
    local door = Doors[id]
    if not door then return end

    changes[id] = (changes[id] or 0) + 1
    GlobalState[DoorKey(id)] = locked
    if locked or not door.closeAfter then return end

    local mine = changes[id]
    SetTimeout(door.closeAfter * 1000, function()
        if changes[id] == mine then setDoor(id, true) end
    end)
end
exports('setDoor', setDoor)
--@if framework=auto

---@param src integer
---@param door table job = lowest grade
---@return boolean
local function mayUse(src, door)
    local job = Framework.job(src)
    local lowest = job and door.jobs[job.name]
    return lowest ~= nil and job.grade >= lowest
end
--@else if framework=standalone

---@param src integer
---@param door table
---@return boolean
local function mayUse(src, door)
    return not not IsPlayerAceAllowed(src, door.right)
end
--@else if framework=esx

local ESX = exports.es_extended:getSharedObject()

---@param src integer
---@param door table
---@return boolean
local function mayUse(src, door)
    local player = ESX.GetPlayerFromId(src)
    local lowest = player and door.jobs[player.job.name]
    return lowest ~= nil and player.job.grade >= lowest
end
--@else if framework=qbcore

local QBCore = exports['qb-core']:GetCoreObject()

---@param src integer
---@param door table
---@return boolean
local function mayUse(src, door)
    local player = QBCore.Functions.GetPlayer(src)
    local job = player and player.PlayerData.job
    local lowest = job and door.jobs[job.name]
    return lowest ~= nil and job.grade.level >= lowest
end
--@else if framework=qbox

---@param src integer
---@param door table
---@return boolean
local function mayUse(src, door)
    local player = exports.qbx_core:GetPlayer(src)
    local job = player and player.PlayerData.job
    local lowest = job and door.jobs[job.name]
    return lowest ~= nil and job.grade.level >= lowest
end
--@else if framework=ox

local Ox = require '@ox_core.lib.init'

---@param src integer
---@param door table job = lowest grade; the grades of ox_core start at 1
---@return boolean
local function mayUse(src, door)
    local player = Ox.GetPlayer(src)
    return player ~= nil and player.getGroup(door.jobs) ~= nil
end
--@else if framework=own

---@param src integer
---@param door table job = lowest grade; the grades of {{core}} start at 1
---@return boolean
local function mayUse(src, door)
    for job, member in pairs(exports['{{core}}']:getGroups(src)) do
        if door.jobs[job] and member.grade >= door.jobs[job] then return true end
    end
    return false
end
--@end

RegisterNetEvent('{{name}}:toggleDoor', function(id)
    local src = source
    local door = type(id) == 'string' and Doors[id]
    if not door then return end

    local now = GetGameTimer()
    if now - (lastTry[src] or -PAUSE) < PAUSE then return end
    lastTry[src] = now

    local ped = GetPlayerPed(src)
    if ped == 0 or #(GetEntityCoords(ped) - door.coords) > door.distance + REACH then return end
    if not mayUse(src, door) then return TriggerClientEvent('{{name}}:doorDenied', src) end
    setDoor(id, not GlobalState[DoorKey(id)])
end)

AddEventHandler('playerDropped', function() lastTry[source] = nil end)

for id, door in pairs(Doors) do GlobalState[DoorKey(id)] = door.locked end

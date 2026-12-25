-- Tells the police about something: Dispatch.alert({ title = 'Shop robbery', code = '10-90', coords = vector3(...), urgent = true })
-- When ps-dispatch or lb-tablet runs, the alert goes there; otherwise every officer on duty gets a message and a blip.
Dispatch = {}

local JOB <const> = 'police'
--@if framework=esx

local ESX = exports.es_extended:getSharedObject()

---@param src integer
---@return boolean
local function isOfficer(src)
    local player = ESX.GetPlayerFromId(src)
    return player ~= nil and player.job.name == JOB and player.job.onDuty ~= false
end
--@else if framework=qbcore

local QBCore = exports['qb-core']:GetCoreObject()

---@param src integer
---@return boolean
local function isOfficer(src)
    local player = QBCore.Functions.GetPlayer(src)
    local job = player and player.PlayerData.job
    return job ~= nil and job.name == JOB and job.onduty == true
end
--@else if framework=qbox

---@param src integer
---@return boolean
local function isOfficer(src)
    local player = exports.qbx_core:GetPlayer(src)
    local job = player and player.PlayerData.job
    return job ~= nil and job.name == JOB and job.onduty == true
end
--@else if framework=ox

local Ox = require '@ox_core.lib.init'

---@param src integer
---@return boolean
local function isOfficer(src)
    local player = Ox.GetPlayer(src)
    return player ~= nil and player.get('activeGroup') == JOB -- the active group is what being on duty means here
end
--@else if framework=own

---@param src integer
---@return boolean
local function isOfficer(src)
    local group = exports['{{core}}']:getGroup(src, JOB)
    return group ~= nil and group.active
end
--@end

---@class Alert
---@field title string
---@field code string? radio code like '10-90'
---@field coords vector3
---@field urgent boolean?

---@type table<string, fun(alert: Alert)>
local external = {
    ['ps-dispatch'] = function(alert)
        TriggerEvent('ps-dispatch:server:notify', {
            message = alert.title,
            code = alert.code or '',
            codeName = 'alert',
            icon = 'fas fa-bell',
            coords = alert.coords,
            priority = alert.urgent and 1 or 2,
            jobs = { 'leo' },
            alert = { radius = 0, sprite = 161, color = 1, scale = 1.0, length = 3 },
        })
    end,
    ['lb-tablet'] = function(alert)
        exports['lb-tablet']:AddDispatch({
            title = alert.title,
            description = alert.title,
            code = alert.code or '',
            priority = alert.urgent and 'high' or 'medium',
            location = { label = '', coords = vector2(alert.coords.x, alert.coords.y) },
            time = 300,
            job = JOB,
        })
    end,
}

---@param alert Alert
---@return integer officers how many were told by this script; 0 also when another dispatch took it
function Dispatch.alert(alert)
    for resource, send in pairs(external) do
        if GetResourceState(resource) == 'started' then
            send(alert)
            return 0
        end
    end

    local told = 0
    for _, id in ipairs(GetPlayers()) do
        local src = tonumber(id)
        if isOfficer(src) then
            TriggerClientEvent('{{name}}:dispatch', src, alert.title, alert.code or '', alert.coords, alert.urgent == true)
            told = told + 1
        end
    end
    return told
end

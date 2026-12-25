-- What the framework knows about this player, as one flat table:
--   { cash, bank, job, grade, duty, hunger, thirst, stress }        hunger, thirst and stress from 0 to 100
--@if framework=own
--   job and grade are '' for a character without a job; stress is 0 until Config.Statuses of {{core}} has it
--@end
--   HudData.on(function(data) ... end)      called now and after every change; data is nil while no character is loaded
HudData = {}

local listeners = {} ---@type fun(data: table?)[]
local shown ---@type table?
local waiting = false

---@return table?
local read

local function tell()
    waiting = false
    local data = read()
    local changed = (data == nil) ~= (shown == nil)
    for key, value in pairs(data or {}) do changed = changed or shown[key] ~= value end
    if not changed then return end

    shown = data
    for _, listener in ipairs(listeners) do listener(data) end
end

-- One change of the framework can raise several events: they are answered once, in the next frame.
local function changed()
    if waiting then return end
    waiting = true
    SetTimeout(0, tell)
end

---@param listener fun(data: table?)
function HudData.on(listener)
    listeners[#listeners + 1] = listener
    listener(shown)
end
--@if framework=esx

local ESX = exports.es_extended:getSharedObject()
local player ---@type table?
local status = {} -- from esx_status, when it runs

function read()
    if not player then return nil end
    local money = {}
    for _, account in pairs(player.accounts) do money[account.name] = account.money end
    return {
        cash = money.money or 0,
        bank = money.bank or 0,
        job = player.job.label,
        grade = player.job.grade_label,
        duty = player.job.onDuty ~= false,
        hunger = status.hunger or 100,
        thirst = status.thirst or 100,
        stress = status.stress or 0,
    }
end

RegisterNetEvent('esx:playerLoaded', function(data)
    player = data
    changed()
end)
RegisterNetEvent('esx:onPlayerLogout', function()
    player = nil
    changed()
end)
RegisterNetEvent('esx:setAccountMoney', function(account)
    if not player then return end
    for i, known in pairs(player.accounts) do
        if known.name == account.name then player.accounts[i] = account end
    end
    changed()
end)
RegisterNetEvent('esx:setJob', function(job)
    if not player then return end
    player.job = job
    changed()
end)
AddEventHandler('esx_status:onTick', function(list)
    for _, entry in ipairs(list) do status[entry.name] = math.floor(entry.percent + 0.5) end
    changed()
end)

if ESX.IsPlayerLoaded() then player = ESX.GetPlayerData() end
--@else if framework=own

function read()
    local player = exports['{{core}}']:getCharacter()
    if not player then return nil end

    local job
    for _, group in pairs(player.groups) do
        if group.type == 'job' and (not job or group.active) then job = group end
    end
    return {
        cash = player.accounts.cash or 0,
        bank = player.accounts.bank or 0,
        job = job and job.label or '',
        grade = job and job.gradeLabel or '',
        duty = job ~= nil and job.active,
        hunger = math.floor((player.statuses.hunger or 100) + 0.5),
        thirst = math.floor((player.statuses.thirst or 100) + 0.5),
        stress = math.floor((player.statuses.stress or 0) + 0.5),
    }
end

AddEventHandler('{{core}}:client:loaded', changed)
for _, event in ipairs({ 'unloaded', 'groups', 'money', 'statuses' }) do RegisterNetEvent(('{{core}}:client:%s'):format(event), changed) end
--@else

function read()
--@if framework=qbox
    local player = LocalPlayer.state.isLoggedIn and exports.qbx_core:GetPlayerData()
--@else
    local player = LocalPlayer.state.isLoggedIn and exports['qb-core']:GetPlayerData()
--@end
    if not player or not player.job then return nil end
--@if framework=qbox
    local needs = LocalPlayer.state -- qbx_core keeps them in state bags
--@else
    local needs = player.metadata
--@end
    return {
        cash = player.money.cash,
        bank = player.money.bank,
        job = player.job.label,
        grade = player.job.grade.name,
        duty = player.job.onduty == true,
        hunger = math.floor((needs.hunger or 100) + 0.5),
        thirst = math.floor((needs.thirst or 100) + 0.5),
        stress = math.floor((needs.stress or 0) + 0.5),
    }
end

RegisterNetEvent('QBCore:Client:OnPlayerLoaded', changed)
RegisterNetEvent('QBCore:Client:OnPlayerUnload', changed)
RegisterNetEvent('QBCore:Player:SetPlayerData', changed)
--@if framework=qbcore
RegisterNetEvent('QBCore:Client:OnPlayerUpdated', changed) -- qb-core since May 2026; the one above is for older versions
--@else
for _, need in ipairs({ 'hunger', 'thirst', 'stress' }) do
    AddStateBagChangeHandler(need, ('player:%d'):format(GetPlayerServerId(PlayerId())), changed)
end
--@end
AddStateBagChangeHandler('isLoggedIn', ('player:%d'):format(GetPlayerServerId(PlayerId())), changed)
--@end

changed()

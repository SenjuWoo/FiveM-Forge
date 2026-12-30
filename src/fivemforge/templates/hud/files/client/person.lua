-- Money and job, from whatever framework runs. Nothing here needs one: exports['{{name}}']:set('cash', 1200) works alone.
---@type { cash: integer?, bank: integer?, job: string?, grade: string?, belt: boolean? }
Person = {}

---@param job table? ESX: { label, grade_label }, QBCore and Qbox: { label, grade = { name } }
local function setJob(job)
    if type(job) ~= 'table' then return end
    Person.job = job.label
    Person.grade = job.grade_label or type(job.grade) == 'table' and job.grade.name or nil
end

---@param account table ESX: { name = 'money' or 'bank', money = 500 }
local function setAccount(account)
    if account.name == 'money' then Person.cash = account.money elseif account.name == 'bank' then Person.bank = account.money end
end

-- ESX
local function fromESX(player)
    for _, account in ipairs(player.accounts or {}) do setAccount(account) end
    setJob(player.job)
end

RegisterNetEvent('esx:playerLoaded', fromESX)
RegisterNetEvent('esx:setAccountMoney', setAccount)
RegisterNetEvent('esx:setJob', setJob)

-- QBCore and Qbox
local function fromQB(player)
    if player.money then Person.cash, Person.bank = player.money.cash, player.money.bank end
    setJob(player.job)
end

RegisterNetEvent('QBCore:Player:SetPlayerData', fromQB)

RegisterNetEvent('QBCore:Client:OnPlayerUpdated', function(key, value) -- qb-core since May 2026 sends single keys
    if key == 'all' then fromQB(value) elseif key == 'money' or key == 'job' then fromQB({ [key] = value }) end
end)

-- ox_core keeps cash as an item. It tells the client nothing about bank and job: set them from your own script.
AddEventHandler('ox_inventory:itemCount', function(name, count)
    if name == 'money' and GetResourceState('ox_core') == 'started' then Person.cash = count end
end)

CreateThread(function() -- this script was started while the player was already playing
    if GetResourceState('es_extended') == 'started' then
        local ESX = exports.es_extended:getSharedObject()
        if ESX.IsPlayerLoaded() then fromESX(ESX.PlayerData) end
    elseif GetResourceState('qbx_core') == 'started' then
        fromQB(exports.qbx_core:GetPlayerData() or {})
    elseif GetResourceState('qb-core') == 'started' then
        fromQB(exports['qb-core']:GetCoreObject().Functions.GetPlayerData() or {})
    end
end)

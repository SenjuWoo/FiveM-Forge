local QBCore = exports['qb-core']:GetCoreObject()
local PlayerData = QBCore.Functions.GetPlayerData()
local open = false

RegisterNetEvent('QBCore:Client:OnPlayerLoaded', function()
    PlayerData = QBCore.Functions.GetPlayerData()
    open = true
end)

RegisterNetEvent('QBCore:Client:OnPlayerUnload', function()
    PlayerData = {}
    open = false
end)

RegisterNetEvent('QBCore:Client:OnJobUpdate', function(JobInfo)
    PlayerData.job = JobInfo
end)

RegisterNetEvent('qb-bakery:client:drank', function()
    QBCore.Functions.Notify('Refreshing', 'success')
end)

RegisterNetEvent('qb-bakery:client:closed', function()
    open = false
end)

local function bake()
    QBCore.Functions.TriggerCallback('qb-bakery:server:bake', function(ok, result)
        if ok then
            QBCore.Functions.Notify(('Bread number %d'):format(result), 'success', 3000)
        else
            QBCore.Functions.Notify(result, 'error')
        end
    end, 1)
end

RegisterCommand('bake', bake, false)
RegisterCommand('baker', function()
    local sales = QBCore.Functions.TriggerCallback('qb-bakery:server:sales')
    QBCore.Functions.Notify(('%s, %d sold, %s'):format(PlayerData.job.name, sales, open and 'open' or 'closed'))
end, false)

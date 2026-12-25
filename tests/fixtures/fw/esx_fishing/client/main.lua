local near = false

RegisterNetEvent('esx:playerLoaded', function(xPlayer)
    print(('fishing is ready for %s'):format(xPlayer.job.name))
end)

RegisterNetEvent('esx:setJob', function(job)
    if job.name == Config.BonusJob then
        ESX.ShowNotification('Fish sells for more now', 'info')
    end
end)

CreateThread(function()
    while true do
        local close = #(GetEntityCoords(PlayerPedId()) - Config.Pond) < Config.Reach
        if close ~= near then
            near = close
            if near then ESX.TextUI('Cast with /fish') else ESX.HideUI() end
        end
        Wait(500)
    end
end)

RegisterCommand('fish', function()
    if not near then return end
    ESX.TriggerServerCallback('esx_fishing:catch', function(caught, message)
        ESX.ShowNotification(message, caught and 'success' or 'error')
    end)
end, false)

RegisterCommand('fishprice', function()
    local job = ESX.PlayerData.job
    ESX.ShowNotification(('%s of grade %d has $%d'):format(job.label, job.grade, ESX.GetAccount('money').money))
end, false)

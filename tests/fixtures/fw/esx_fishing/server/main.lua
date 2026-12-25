local lastCatch, welcomed = {}, {}

local function atPond(playerId)
    return #(GetEntityCoords(GetPlayerPed(playerId)) - Config.Pond) < Config.Reach
end

AddEventHandler('esx:playerLoaded', function(playerId, xPlayer, isNew)
    welcomed[playerId] = true
    xPlayer.showNotification(('Welcome back %s, you have %d fish'):format(xPlayer.getName(), xPlayer.getInventoryItem(Config.Fish).count))
end)

AddEventHandler('esx:playerDropped', function(playerId)
    lastCatch[playerId], welcomed[playerId] = nil, nil
end)

ESX.RegisterServerCallback('esx_fishing:catch', function(source, cb)
    local xPlayer = ESX.GetPlayerFromId(source)
    local now = GetGameTimer()
    if not xPlayer or not atPond(source) then return cb(false, 'You are not at the pond') end
    if lastCatch[source] and now - lastCatch[source] < Config.Wait then
        return cb(false, 'The fish do not bite yet')
    end
    if xPlayer.getInventoryItem(Config.Bait).count < 1 then
        cb(false, 'You need bait')
    elseif not xPlayer.canCarryItem(Config.Fish, 1) then
        cb(false, 'Your bag is full')
    else
        lastCatch[source] = now
        xPlayer.removeInventoryItem(Config.Bait, 1)
        xPlayer.addInventoryItem(Config.Fish, 1)
        cb(true, 'A fish!')
    end
end)

RegisterNetEvent('esx_fishing:sell', function()
    local xPlayer = ESX.GetPlayerFromId(source)
    if not xPlayer or not atPond(xPlayer.source) then return end

    local job = xPlayer.getJob()
    local fish = xPlayer.getInventoryItem(Config.Fish)
    if fish.count < 1 then return xPlayer.showNotification('Nothing to sell', 'error') end
    if not xPlayer.removeInventoryItem(Config.Fish, fish.count) then return end

    local price = fish.count * Config.Price
    if job.name == Config.BonusJob and job.grade > 0 then
        price = ESX.Math.Round(price * 1.5)
    end
    xPlayer.addMoney(price, 'fish')
    TriggerClientEvent('esx:showNotification', xPlayer.source, ('Sold for $%d'):format(price), 'success')
end)

RegisterNetEvent('esx_fishing:buyBait', function(count)
    local src = source
    local xPlayer = ESX.GetPlayerFromId(src)
    if not xPlayer or math.type(count) ~= 'integer' or count < 1 or count > 50 or not atPond(src) then return end
    local cost = count * Config.BaitPrice
    if xPlayer.getMoney() < cost then return xPlayer.showNotification('You cannot pay that', 'error') end
    xPlayer.removeMoney(cost, 'bait')
    xPlayer.addInventoryItem(Config.Bait, count)
end)

-- the boss pays everyone of the job who is on the server
RegisterNetEvent('esx_fishing:payday', function()
    local boss = ESX.GetPlayerFromId(source)
    if not boss or boss.getJob().name ~= Config.BonusJob or boss.getJob().grade_name ~= 'boss' then return end
    for _, xPlayer in pairs(ESX.GetExtendedPlayers()) do
        if xPlayer.getJob().name == Config.BonusJob then
            xPlayer.addAccountMoney('bank', Config.Payday, 'payday')
        end
    end
end)

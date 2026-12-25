local QBCore = exports['qb-core']:GetCoreObject()
local baked = {}

MySQL.ready(function()
    MySQL.query.await('CREATE TABLE IF NOT EXISTS bakery_sales (id INT AUTO_INCREMENT PRIMARY KEY, seller VARCHAR(60), price INT)')
end)

local function nearBench(src)
    return #(GetEntityCoords(GetPlayerPed(src)) - Config.Bench) < 10.0
end

-- buys flour with the account from the config
RegisterNetEvent('qb-bakery:server:buyFlour', function(amount)
    local src = source
    local Player = QBCore.Functions.GetPlayer(src)
    amount = math.tointeger(amount)
    if not Player or not amount or amount < 1 or amount > 10 or not nearBench(src) then return end
    if Player.Functions.RemoveMoney(Config.PayWith, amount * Config.Flour.price, 'flour') then
        Player.Functions.AddItem(Config.Flour.item, amount)
        TriggerClientEvent('qb-inventory:client:ItemBox', src, QBCore.Shared.Items[Config.Flour.item], 'add')
        TriggerClientEvent('QBCore:Notify', src, 'You bought flour', 'success')
    else
        TriggerClientEvent('QBCore:Notify', src, 'You cannot pay that', 'error', 5000)
    end
end)

QBCore.Functions.CreateCallback('qb-bakery:server:bake', function(source, cb, amount)
    local Player = QBCore.Functions.GetPlayer(source)
    if not Player or not nearBench(source) or math.type(amount) ~= 'integer' or amount < 1 or amount > 10 then
        cb(false, 'not here')
        return
    end
    if not Player.Functions.RemoveItem(Config.Flour.item, amount) then return cb(false, 'no flour') end
    Player.Functions.AddItem(Config.Bread.item, amount, false, { baker = Player.PlayerData.charinfo.firstname })
    baked[Player.PlayerData.citizenid] = (baked[Player.PlayerData.citizenid] or 0) + 1
    cb(true, baked[Player.PlayerData.citizenid])
end)

-- the number comes from the database, so this one answers later
QBCore.Functions.CreateCallback('qb-bakery:server:sales', function(source, cb)
    MySQL.query('SELECT COUNT(*) AS n FROM bakery_sales', {}, function(rows)
        cb(rows[1].n)
    end)
end)

RegisterNetEvent('qb-bakery:server:sell', function()
    local src = source
    local Player = QBCore.Functions.GetPlayer(src)
    if not Player or not nearBench(src) then return end
    local bread = Player.Functions.GetItemByName(Config.Bread.item)
    if not bread or bread.amount < 1 then
        return TriggerClientEvent('QBCore:Notify', src, 'No bread left', 'primary')
    end
    if exports['qb-inventory']:RemoveItem(src, Config.Bread.item, 1) then
        local price = Config.Bread.price
        if Player.PlayerData.job.name == 'police' and Player.PlayerData.job.grade.level >= 1 then
            price = price * 2
        end
        Player.Functions.AddMoney('bank', price, 'bread')
        MySQL.insert('INSERT INTO bakery_sales (seller, price) VALUES (?, ?)', { Player.PlayerData.citizenid, price })
    end
end)

QBCore.Functions.CreateUseableItem('lemonade', function(source)
    local Player = QBCore.Functions.GetPlayer(source)
    if Player and Player.Functions.GetItemByName('lemonade') then
        Player.Functions.RemoveItem('lemonade', 1)
        TriggerClientEvent('qb-bakery:client:drank', source)
    end
end)

AddEventHandler('QBCore:Server:OnPlayerUnload', function(src)
    TriggerClientEvent('qb-bakery:client:closed', src)
end)

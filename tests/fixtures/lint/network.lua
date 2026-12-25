-- Cases for lint/network.py and lint/enhanced.py, read by tests/test_lint.py. The form is explained in scripts.lua.

--@ EVENT-UNREGISTERED bad client.lua
TriggerServerEvent('case:hello') --!
--@ + server.lua
AddEventHandler('case:hello', function() print(source) end)
--@ EVENT-UNREGISTERED good client.lua
TriggerServerEvent('case:hello')
--@ + server.lua
RegisterNetEvent('case:hello')
AddEventHandler('case:hello', function() print(source) end)

--@ EVENT-UNHANDLED bad client.lua
TriggerServerEvent('case:buyItem') --!
--@ + server.lua
RegisterNetEvent('case:buyItems', function() print(source) end)
--@ EVENT-UNHANDLED bad client.lua
print(lib.callback.await('case:price')) --!
--@ + manifest
shared_script '@ox_lib/init.lua'
--@ EVENT-UNHANDLED good client.lua
TriggerServerEvent('case:buy')
TriggerServerEvent('somebody_else:event')
--@ + server.lua
RegisterNetEvent('case:buy', function() print(source) end)

--@ EVENT-SIDE bad client.lua
TriggerEvent('case:save') --!
--@ + server.lua
RegisterNetEvent('case:save', function() print(source) end)
--@ EVENT-SIDE good client.lua
AddEventHandler('case:opened', function() print('open') end)
TriggerEvent('case:opened')

--@ EVENT-ARGS bad client.lua
TriggerServerEvent('case:buy', 'bread', 2, 500) --!
--@ + server.lua
RegisterNetEvent('case:buy', function(item, count) print(item, count) end)
--@ EVENT-ARGS good client.lua
TriggerServerEvent('case:buy', 'bread', 2)
TriggerServerEvent('case:any', 1, 2, 3)
--@ + server.lua
RegisterNetEvent('case:buy', function(item, count) print(item, count) end)
RegisterNetEvent('case:any', function(...) print(...) end)

--@ EVENT-INTERNAL bad server.lua
local ESX = exports.es_extended:getSharedObject()
RegisterNetEvent('case:payout', function(id) --!
    if GetPlayerPed(source) == 0 then return end
    ESX.GetPlayerFromId(id).addMoney(100)
end)
RegisterCommand('pay', function() TriggerEvent('case:payout', 1) end, true)
--@ EVENT-INTERNAL good server.lua
local ESX = exports.es_extended:getSharedObject()
AddEventHandler('case:payout', function(id) ESX.GetPlayerFromId(id).addMoney(100) end)
RegisterCommand('pay', function() TriggerEvent('case:payout', 1) end, true)

--@ CLIENT-AMOUNT bad server.lua
local ESX = exports.es_extended:getSharedObject()
RegisterNetEvent('case:sell', function(price)
    local xPlayer = ESX.GetPlayerFromId(source)
    xPlayer.addMoney(price) --!
end)
--@ CLIENT-AMOUNT bad server.lua
local QBCore = exports['qb-core']:GetCoreObject()
local function pay(player, amount)
    player.Functions.AddMoney('cash', amount) --!
end
QBCore.Functions.CreateCallback('case:sell', function(source, cb, data)
    local total = data.count * 10
    pay(QBCore.Functions.GetPlayer(source), total)
    cb(true)
end)
--@ CLIENT-AMOUNT bad server.lua
local QBCore = exports['qb-core']:GetCoreObject()
RegisterNetEvent('case:sell', function(item, amount, price)
    local Player = QBCore.Functions.GetPlayer(source)
    Player.Functions.RemoveItem(item, amount)
    Player.Functions.AddMoney('cash', amount * price) --!
end)
--@ CLIENT-AMOUNT good server.lua
local ESX = exports.es_extended:getSharedObject()
local last, spot = {}, vector3(1.0, 2.0, 3.0)
RegisterNetEvent('case:sell', function(count)
    local src = source
    if math.type(count) ~= 'integer' or count < 1 or count > 10 then return end
    if #(GetEntityCoords(GetPlayerPed(src)) - spot) > 5.0 then return end
    if (last[src] or 0) + 10 > os.time() then return end
    last[src] = os.time()
    ESX.GetPlayerFromId(src).addMoney(count * 5)
end)
AddEventHandler('playerDropped', function() last[source] = nil end)

--@ CLIENT-ITEM bad server.lua
RegisterNetEvent('case:take', function(name)
    exports.ox_inventory:AddItem(source, name, 1) --!
end)
--@ CLIENT-ITEM good server.lua
local ITEMS, last = { water = true }, {}
RegisterNetEvent('case:take', function(name)
    local src = source
    if not ITEMS[name] or (last[src] or 0) + 10 > os.time() then return end
    last[src] = os.time()
    exports.ox_inventory:AddItem(src, name, 1)
end)
AddEventHandler('playerDropped', function() last[source] = nil end)

--@ CLIENT-TARGET bad server.lua
local ESX = exports.es_extended:getSharedObject()
RegisterNetEvent('case:fine', function(target)
    ESX.GetPlayerFromId(target).removeAccountMoney('bank', 100) --!
end)
--@ CLIENT-TARGET good server.lua
local ESX = exports.es_extended:getSharedObject()
RegisterNetEvent('case:fine', function(target)
    if ESX.GetPlayerFromId(source).job.name ~= 'police' then return end
    ESX.GetPlayerFromId(target).removeAccountMoney('bank', 100)
end)

--@ CLIENT-MODEL bad server.lua
RegisterNetEvent('case:spawn', function(model, at)
    CreateVehicleServerSetter(model, 'automobile', at.x, at.y, at.z, 0.0) --!
end)
--@ CLIENT-MODEL good server.lua
local CARS = { taxi = `taxi` }
RegisterNetEvent('case:spawn', function(name)
    local src = source
    local model = CARS[name]
    if not model or not IsPlayerAceAllowed(src, 'case.spawn') then return end
    CreateVehicleServerSetter(model, 'automobile', 1.0, 2.0, 3.0, 0.0)
end)

--@ CLIENT-SQL bad server.lua
RegisterNetEvent('case:find', function(name)
    MySQL.query.await("SELECT * FROM users WHERE name = '" .. name .. "'") --!
end)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'
--@ CLIENT-SQL good server.lua
RegisterNetEvent('case:find', function(name)
    MySQL.query.await('SELECT * FROM users WHERE name = ?', { name })
end)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'

--@ CLIENT-EXEC bad server.lua
RegisterNetEvent('case:admin', function(line)
    ExecuteCommand(line) --!
end)
--@ CLIENT-EXEC good server.lua
local WORDS = { day = 'time 12 0', night = 'time 0 0' }
RegisterNetEvent('case:admin', function(key)
    local src = source
    if not IsPlayerAceAllowed(src, 'case.time') or not WORDS[key] then return end
    ExecuteCommand(WORDS[key])
end)

--@ CLIENT-EXEC bad server.lua
RegisterNetEvent('case:note', function(id, text)
    if not id:match('[%w_]+') then return end
    SaveResourceFile(GetCurrentResourceName(), 'notes/' .. id .. '.txt', text, -1) --!
end)
--@ CLIENT-EXEC good server.lua
local function goodId(v) return type(v) == 'string' and #v < 40 and v:match('^[%w_]+$') ~= nil end
RegisterNetEvent('case:note', function(id, text)
    if not goodId(id) then return end
    SaveResourceFile(GetCurrentResourceName(), 'notes/' .. id .. '.txt', text, -1)
end)
RegisterCommand('case:redo', function(src, args)
    if src ~= 0 and not IsPlayerAceAllowed(src, 'case.redo') then return end
    ExecuteCommand('ensure ' .. args[1])
end, false)

--@ GUARD-INVERTED bad server.lua
local function isWorker(src) return Player(src).state.job == 'worker' end
RegisterNetEvent('case:cone', function(netId)
    local src = source
    local cone = NetworkGetEntityFromNetworkId(netId)
    if not DoesEntityExist(cone) then return end
    if not isWorker(src) then return DeleteEntity(cone) end --!
    Entity(cone).state:set('cone', true, true)
end)
--@ GUARD-INVERTED good server.lua
local function isWorker(src) return Player(src).state.job == 'worker' end
RegisterNetEvent('case:cone', function(netId)
    local src = source
    local cone = NetworkGetEntityFromNetworkId(netId)
    if not DoesEntityExist(cone) then return end
    if not isWorker(src) then return end
    Entity(cone).state:set('cone', true, true)
end)

--@ CLIENT-TABLE bad server.lua
local use = {}
use.letter = function(src, item) TriggerClientEvent('case:letter', src, item.metadata.text) end
RegisterNetEvent('case:useItem', function(item)
    local src = source
    if exports.ox_inventory:GetItemCount(src, item.name) < 1 or not use[item.name] then return end
    use[item.name](src, item) --!
end)
--@ + client.lua
RegisterNetEvent('case:letter', function(text) print(text) end)
--@ CLIENT-TABLE good server.lua
local use = {}
use.letter = function(src, item) TriggerClientEvent('case:letter', src, item.metadata.text) end
RegisterNetEvent('case:useItem', function(slot)
    local src = source
    local item = exports.ox_inventory:GetSlot(src, slot)
    if not item or not use[item.name] then return end
    use[item.name](src, item)
end)
--@ + client.lua
RegisterNetEvent('case:letter', function(text) print(text) end)

--@ CLIENT-EVENT bad server.lua
RegisterNetEvent('case:relay', function(name, target, data)
    TriggerClientEvent(name, target, data) --!
end)
--@ CLIENT-EVENT good server.lua
RegisterNetEvent('case:wave', function()
    TriggerClientEvent('case:waved', -1, source)
end)
--@ + client.lua
RegisterNetEvent('case:waved', function(who) print(who) end)

--@ CLIENT-LOOP bad server.lua
RegisterNetEvent('case:many', function(count)
    for i = 1, count do print(i) end --!
end)
--@ CLIENT-LOOP good server.lua
RegisterNetEvent('case:many', function(count)
    if math.type(count) ~= 'integer' or count < 1 or count > 20 then return end
    for i = 1, count do print(i) end
end)

--@ REWARD-OPEN bad server.lua
RegisterNetEvent('case:finished', function()
    exports.ox_inventory:AddItem(source, 'money', 500) --!
end)
--@ REWARD-OPEN good server.lua
local jobs = {}
RegisterNetEvent('case:start', function() jobs[source] = os.time() end)
RegisterNetEvent('case:finished', function()
    local src = source
    local began = jobs[src]
    if not began or os.time() - began < 60 then return end
    jobs[src] = nil
    exports.ox_inventory:AddItem(src, 'money', 500)
end)
AddEventHandler('playerDropped', function() jobs[source] = nil end)

--@ REWARD-UNLIMITED bad server.lua
local spot = vector3(1.0, 2.0, 3.0)
RegisterNetEvent('case:collect', function()
    local src = source
    if #(GetEntityCoords(GetPlayerPed(src)) - spot) > 3.0 then return end
    exports.ox_inventory:AddItem(src, 'apple', 1) --!
end)
--@ REWARD-UNLIMITED good server.lua
local spot, last = vector3(1.0, 2.0, 3.0), {}
RegisterNetEvent('case:collect', function()
    local src = source
    if #(GetEntityCoords(GetPlayerPed(src)) - spot) > 3.0 then return end
    local now = os.time()
    if (last[src] or 0) + 30 > now then return end
    last[src] = now
    exports.ox_inventory:AddItem(src, 'apple', 1)
end)
AddEventHandler('playerDropped', function() last[source] = nil end)

--@ PAY-UNCHECKED bad server.lua
RegisterNetEvent('case:buy', function()
    local src = source
    exports.ox_inventory:RemoveItem(src, 'money', 5) --!
    exports.ox_inventory:AddItem(src, 'bread', 1)
end)
--@ PAY-UNCHECKED good server.lua
RegisterNetEvent('case:buy', function()
    local src = source
    if not exports.ox_inventory:RemoveItem(src, 'money', 5) then return end
    exports.ox_inventory:AddItem(src, 'bread', 1)
end)

--@ RACE bad server.lua
local ESX = exports.es_extended:getSharedObject()
RegisterNetEvent('case:buy', function()
    local src = source
    local xPlayer = ESX.GetPlayerFromId(src)
    if xPlayer.getMoney() < 100 then return end
    MySQL.insert.await('INSERT INTO sales (who) VALUES (?)', { xPlayer.identifier })
    xPlayer.removeMoney(100) --!
    xPlayer.addInventoryItem('bread', 1)
end)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'
--@ RACE good server.lua
local ESX = exports.es_extended:getSharedObject()
RegisterNetEvent('case:buy', function()
    local src = source
    local xPlayer = ESX.GetPlayerFromId(src)
    if xPlayer.getMoney() < 100 then return end
    xPlayer.removeMoney(100)
    MySQL.insert.await('INSERT INTO sales (who) VALUES (?)', { xPlayer.identifier })
    xPlayer.addInventoryItem('bread', 1)
end)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'

--@ SQL-CONCAT bad server.lua
local function load(name)
    return MySQL.query.await('SELECT * FROM users WHERE name = "' .. name .. '"') --!
end
RegisterCommand('load', function(_, args) print(load(args[1])) end, true)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'
--@ SQL-CONCAT good server.lua
local TABLE = 'users'
local function load(ids)
    local marks = ('?,'):rep(#ids - 1) .. '?'
    return MySQL.query.await('SELECT * FROM ' .. TABLE .. ' WHERE id IN (' .. marks .. ')', ids)
end
RegisterCommand('load', function(_, args) print(load(args)) end, true)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'

--@ SECRET bad shared.lua
Config = {
    log = 'https://discord.com/api/webhooks/000000000000000000/EXAMPLE-ONLY-NOT-A-REAL-TOKEN', --!
}
--@ SECRET bad client.lua
local api_key = 'invented0for0this0test0only0' --!
print(api_key)
--@ SECRET good server.lua
local log = 'https://discord.com/api/webhooks/000000000000000000/EXAMPLE-ONLY-NOT-A-REAL-TOKEN'
print(log)

--@ SECRET-CONVAR bad server.lua
SetConvarReplicated('case_webhook', 'x') --!
--@ SECRET-CONVAR good server.lua
SetConvar('case_webhook', 'x')
SetConvarReplicated('case_locale', 'en')

--@ BROADCAST bad server.lua
local players = {}
RegisterCommand('add', function(src) players[#players + 1] = src end, true)
CreateThread(function()
    while true do
        Wait(5000)
        TriggerClientEvent('case:players', -1, players) --!
    end
end)
--@ + client.lua
RegisterNetEvent('case:players', function(list) print(#list) end)
--@ BROADCAST good server.lua
local players = {}
RegisterCommand('add', function(src)
    players[#players + 1] = src
    TriggerClientEvent('case:added', -1, src)
end, true)
--@ + client.lua
RegisterNetEvent('case:added', function(id) print(id) end)

--@ STATE-LOCAL bad client.lua
LocalPlayer.state.crouched = true --!
--@ + server.lua
RegisterCommand('who', function(src) print(Player(src).state.crouched) end, true)
--@ STATE-LOCAL good client.lua
LocalPlayer.state:set('crouched', true, true)
LocalPlayer.state.open = true
--@ + server.lua
RegisterCommand('who', function(src) print(Player(src).state.crouched) end, true)

--@ STATE-NESTED bad server.lua
RegisterCommand('open', function() GlobalState.doors.front = true end, true) --!
--@ STATE-NESTED good server.lua
RegisterCommand('open', function()
    local doors = GlobalState.doors or {}
    doors.front = true
    GlobalState.doors = doors
end, true)

--@ STATE-HANDLER-READ bad client.lua
AddStateBagChangeHandler('fuel', '', function(bag)
    local car = GetEntityFromStateBagName(bag)
    SetVehicleFuelLevel(car, Entity(car).state.fuel) --!
end)
--@ STATE-HANDLER-READ good client.lua
AddStateBagChangeHandler('fuel', '', function(bag, _, value)
    local car = GetEntityFromStateBagName(bag)
    if car ~= 0 then SetVehicleFuelLevel(car, value + 0.0) end
end)

--@ STATE-FILTER bad client.lua
AddStateBagChangeHandler('fuel', 'entity:*', function(bag, _, value) print(bag, value) end) --!
--@ STATE-FILTER good client.lua
AddStateBagChangeHandler('fuel', '', function(bag, _, value) print(bag, value) end)
AddStateBagChangeHandler('', 'global', function(_, key, value) print(key, value) end)

--@ STATE-TRUST bad client.lua
LocalPlayer.state:set('onDuty', true, true)
--@ + server.lua
RegisterCommand('gun', function(src)
    if Player(src).state.onDuty then print('armed') end --!
end, false)
--@ STATE-TRUST good client.lua
print(LocalPlayer.state.onDuty)
--@ + server.lua
RegisterCommand('duty', function(src) Player(src).state.onDuty = true end, true)
RegisterCommand('gun', function(src)
    if Player(src).state.onDuty then print('armed') end
end, false)

--@ PLAYER-TABLE bad server.lua
local seen = {}
RegisterNetEvent('case:seen', function() seen[source] = os.time() end) --!
RegisterCommand('seen', function() print(json.encode(seen)) end, true)
--@ PLAYER-TABLE good server.lua
local seen = {}
RegisterNetEvent('case:seen', function() seen[source] = os.time() end)
AddEventHandler('playerDropped', function() seen[source] = nil end)

--@ ENH-LOOP-VAR bad client.lua enhanced
for i = 1, 3 do
    i = i * 2 --!
    print(i)
end
--@ ENH-LOOP-VAR good client.lua enhanced
for i = 1, 3 do
    local n = i * 2
    print(n)
end
for k, v in pairs({ 1 }) do
    v = v + 1
    print(k, v)
end

--@ ENH-ID-REUSE bad server.lua enhanced
local names = {}
RegisterNetEvent('case:join', function()
    local src = source
    Wait(500)
    names[src] = 'x' --!
end)
AddEventHandler('playerDropped', function() names[source] = nil end)
--@ ENH-ID-REUSE good server.lua enhanced
local names = {}
RegisterNetEvent('case:join', function()
    local src = source
    Wait(500)
    if not DoesPlayerExist(src) then return end
    names[src] = 'x'
end)
AddEventHandler('playerDropped', function() names[source] = nil end)

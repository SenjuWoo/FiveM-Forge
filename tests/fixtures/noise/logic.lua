-- Cases for lint/logic.py, read by tests/test_lint.py. Format as in fixtures/lint.

--@ FORMAT-ARGS bad server.lua
local name, amount = 'Ada', 5
print(('%s paid %d'):format(name)) --!
print(string.format('%s paid', name, amount)) --!
print(('%d%% of %s'):format(amount)) --!
print(('5% off for ' .. '%s'):format(name)) --!
print(('%y'):format(amount)) --!
--@ FORMAT-ARGS good server.lua
local name, amount = 'Ada', 5
local function both() return name, amount end
print(('%s paid %d'):format(name, amount))
print(('%s paid %5.2f, 100%%'):format(name, amount))
print(('%s paid %d'):format(both()))
print(string.format('%s', name))
print(string.format('done'))
print(string.format(name, amount, amount))
local function all(...) return ('%s %s %s'):format(...) end
print(all(1, 2, 3))

--@ AND-OR bad shared.lua
local set = { open = false }
local open = set.open ~= nil and set.open or true --!
local closed = set.open and nil or 'closed' --!
local free = set.price and set.price == 0 or true --!
local hidden = set.open == false and false or nil --!
print(open, closed, free, hidden)
--@ AND-OR good shared.lua
local set = { open = false, count = 3 }
local open = set.open == nil or set.open
local count = set.count ~= nil and set.count or 0
local word = set.open and 'open' or 'closed'
local same = set.count and set.count == 3 or set.open == true
if set.open and set.count == 3 or set.count == 4 then print('yes') end
print(open, count, word, same, set.open and true or nil)
--@ + manifest
shared_script 'shared.lua'

--@ STOP-WAIT bad server.lua
local stock = { bread = 5, water = 6 }
local function save(name, count) MySQL.update.await('UPDATE stock SET count = ? WHERE name = ?', { count, name }) end
AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for name, count in pairs(stock) do save(name, count) end --!
end)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'
dependency 'oxmysql'
--@ STOP-WAIT bad client.lua
AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    DoScreenFadeOut(500)
    Wait(500) --!
    DoScreenFadeIn(500)
end)
--@ STOP-WAIT bad client.lua
local box
local function carry(on)
    if not on then return end
    while not HasModelLoaded('prop_cs_cardboard_box') do Wait(0) end
    box = CreateObject('prop_cs_cardboard_box', 0.0, 0.0, 0.0, true, true, false)
end
AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    carry(true) --!
    DeleteEntity(box)
end)
--@ STOP-WAIT good client.lua
local box
local function load(model)
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end
end
local function carry(on)
    if on and not box then
        load('prop_cs_cardboard_box')
        box = CreateObject('prop_cs_cardboard_box', 0.0, 0.0, 0.0, true, true, false)
    elseif not on and box then
        DeleteEntity(box)
        box = nil
    end
end
local function hold(on)
    if not on then
        ClearPedTasks(PlayerPedId())
        return
    end
    load('prop_cs_cardboard_box')
end
AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    carry(false)
    hold(false)
    SetNuiFocus(false, false)
end)
--@ STOP-WAIT good server.lua
local stock = { bread = 5, water = 6 }
AddEventHandler('onResourceStop', function(resource)
    if resource == 'weather' then
        Wait(1000)
        print('weather is back')
        TriggerEvent('case:weather')
        return
    end
    if resource ~= GetCurrentResourceName() then return end
    for name, count in pairs(stock) do MySQL.update('UPDATE stock SET count = ? WHERE name = ?', { count, name }) end
    MySQL.update.await('UPDATE stock SET saved = 1')
end)
--@ + manifest
server_script '@oxmysql/lib/MySQL.lua'
dependency 'oxmysql'

--@ CLEANUP-NAME bad client.lua
local box = CreateObject('prop_cs_cardboard_box', 0.0, 0.0, 0.0, true, true, false)
AddEventHandler('onResourceStop', function(resource) --!
    DeleteEntity(box)
end)
--@ CLEANUP-NAME good client.lua
local commands = {}
AddEventHandler('onClientResourceStop', function(resource)
    Wait(500)
    commands = GetRegisteredCommands()
    TriggerEvent('case:commands', commands)
end)
--@ STOP-WAIT good client.lua
local commands = {}
AddEventHandler('onClientResourceStop', function(resource)
    Wait(500)
    commands = GetRegisteredCommands()
    TriggerEvent('case:commands', commands)
end)

--@ STOP-WAIT good server.lua
local stock = { bread = 5 }
AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    local ok, reason = pcall(MySQL.update.await, 'UPDATE stock SET count = ? WHERE name = ?', { stock.bread, 'bread' })
    if not ok then lib.print.error(reason) end
end)
--@ + manifest
shared_script '@ox_lib/init.lua'
server_script '@oxmysql/lib/MySQL.lua'
dependencies { 'ox_lib', 'oxmysql' }

--@ STOP-WAIT good client.lua
local camera
local function leave(at)
    if at then
        DoScreenFadeOut(500)
        while not IsScreenFadedOut() do Wait(0) end
        SetEntityCoords(PlayerPedId(), at.x, at.y, at.z, false, false, false, false)
    end
    DestroyCam(camera, false)
end
RegisterCommand('leave', function() leave(vector3(1.0, 2.0, 3.0)) end, false)
AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then leave() end
end)

--@ SELF-RESTART bad server.lua
RegisterCommand('again', function() ExecuteCommand('restart ' .. GetCurrentResourceName()) end, true) --!
--@ SELF-RESTART bad server.lua
local me = GetCurrentResourceName()
RegisterCommand('again', function() ExecuteCommand(('ensure %s'):format(me)) end, true) --!
--@ SELF-RESTART bad server.lua
RegisterCommand('off', function() StopResource(GetCurrentResourceName()) end, true) --!

--@ SELF-RESTART bad server.lua
local line = 'restart ' .. GetCurrentResourceName()
RegisterCommand('again', function() ExecuteCommand(line) end, true) --!

--@ SELF-RESTART good server.lua
RegisterCommand('again', function(_, args)
    if args[1] ~= GetCurrentResourceName() then ExecuteCommand('restart ' .. args[1]) end
end, true)
--@ SELF-RESTART good shared.lua
if not IsDuplicityVersion() then ExecuteCommand('restart ' .. GetCurrentResourceName()) end
--@ SELF-RESTART good server.lua
RegisterCommand('off', function() StopResource('some_other_resource') end, true)
print('started ' .. GetCurrentResourceName())

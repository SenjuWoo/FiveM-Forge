-- Cases for lint/scripts.py, read by tests/test_lint.py.
-- `--@ RULE bad|good <file>` starts a resource called `case`, `--@ + <file>` adds a file to it, `--!` marks the line a finding has to name.

--@ UNKNOWN-GLOBAL bad client.lua
CreateThread(function()
    local ped = PlayerPedID() --!
    SetEntityHeading(ped, 90.0)
end)
--@ UNKNOWN-GLOBAL bad server.lua
RegisterCommand('pay', function(src)
    Bank.give(src, 5) --!
end, true)
--@ UNKNOWN-GLOBAL good server.lua
Bank = {}
function Bank.give(src, n) print(src, n) end
RegisterCommand('pay', function(src)
    Bank.give(src, 5)
    if Later then Later() end
    if type(Other) == 'function' then Other() end
end, true)

--@ THREAD-ARGS bad client.lua
local function close(keep) print(keep) end
RegisterCommand('close', function() SetTimeout(500, close) end, false) --!
--@ THREAD-ARGS bad server.lua
function Save(owner, all) print(owner, all) end
Citizen.CreateThread(Save) --!
--@ THREAD-ARGS good client.lua
local function close(keep) print(keep) end
local function tick() print('tick') end
local function late(_) print('late') end
SetTimeout(500, function() close(true) end)
CreateThread(tick)
SetTimeout(500, late)

--@ NATIVE-SIDE bad server.lua
RegisterCommand('where', function(src)
    print(PlayerPedId()) --!
end, true)
--@ NATIVE-SIDE bad client.lua
print(GetPlayerIdentifiers(PlayerId())) --!
--@ NATIVE-SIDE bad server.js
on('playerJoining', () => {
  console.log(PlayerPedId()) //!
})
--@ NATIVE-SIDE good server.lua
RegisterCommand('where', function(src) print(GetPlayerPed(src)) end, true)
--@ NATIVE-SIDE good shared.lua
if IsDuplicityVersion() then print(GetPlayerPed(1)) else print(PlayerPedId()) end

--@ NATIVE-ENHANCED bad client.lua
UnregisterCommand(5) --!
--@ NATIVE-ENHANCED good client.lua
if IsGameEnhancedVersion() then UnregisterCommand(5) end
SetVehicleFixed(GetVehiclePedIsIn(PlayerPedId(), false))
--@ NATIVE-ENHANCED bad server.lua
RegisterCommand('repair', function(source)
    SetVehicleFixed(GetVehiclePedIsIn(GetPlayerPed(source), false)) --!
end, true)

--@ NATIVE-ARGS bad client.lua
local ped = PlayerPedId()
SetEntityHealth('200', ped) --!
SetEntityCoords({ x = 1.0, y = 2.0, z = 3.0 }, 1.0, 2.0, 3.0) --!
FreezeEntityPosition() --!
--@ NATIVE-ARGS good client.lua
local ped = PlayerPedId()
SetEntityHealth(ped, 200)
SetEntityCoords(ped, vector3(1.0, 2.0, 3.0))
FreezeEntityPosition(ped, true)
RequestModel('adder')

--@ NATIVE-FLOAT bad client.lua
local ped = PlayerPedId()
SetEntityHeading(ped, 90) --!
SetEntityHealth(ped, 400 / 2) --!
SetEntityHealth(ped, 150.0) --!
--@ NATIVE-FLOAT good client.lua
local ped = PlayerPedId()
SetEntityHeading(ped, 90.0)
SetEntityHeading(ped, 0)
SetEntityHealth(ped, 400 // 2)
--@ NATIVE-FLOAT good client.lua
SetEntityHeading(PlayerPedId(), 90)
--@ + manifest
use_experimental_fxv2_oal 'yes'

--@ BOOL-COMPARE bad client.lua
local ped = PlayerPedId()
if IsPedInAnyVehicle(ped, false) == true then print('in') end --!
local dead = IsEntityDead(ped)
if dead ~= true then print('alive') end --!
--@ BOOL-COMPARE good client.lua
local ped = PlayerPedId()
if IsPedInAnyVehicle(ped, false) then print('in') end
if IsEntityDead(ped) == false then print('alive') end
if IsEntityDead(ped) == 1 then print('dead') end

--@ BOOL-OUT bad client.lua
local _, hit, at = GetShapeTestResult(StartShapeTestRay(0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1, 0, 7))
if hit then print(at) end --!
--@ BOOL-OUT good client.lua
local _, hit, at = GetShapeTestResult(StartShapeTestRay(0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1, 0, 7))
if hit == 1 then print(at) end

--@ SOURCE-LATE bad server.lua
RegisterNetEvent('case:hello', function()
    Wait(100)
    print(GetPlayerName(source)) --!
end)
--@ SOURCE-LATE bad server.js
onNet('case:hello', async () => {
  await new Promise((r) => setTimeout(r, 100))
  console.log(GetPlayerName(source)) //!
})
--@ SOURCE-LATE good server.lua
RegisterNetEvent('case:hello', function()
    local src = source
    Wait(100)
    print(GetPlayerName(src))
end)
RegisterNetEvent('case:now', function() print(GetPlayerName(source)) end)
--@ SOURCE-LATE good server.js
onNet('case:hello', async () => {
  const src = source
  await new Promise((r) => setTimeout(r, 100))
  console.log(GetPlayerName(src))
})

--@ LOOP-NO-WAIT bad client.lua
CreateThread(function()
    while true do --!
        print(GetGameTimer())
    end
end)
RequestModel('adder')
while not HasModelLoaded('adder') do end --!
--@ LOOP-NO-WAIT bad server.js
setImmediate(() => {
  while (true) { console.log(1) } //!
})
--@ LOOP-NO-WAIT good client.lua
local function rest() Wait(500) end
CreateThread(function()
    while true do
        print(GetGameTimer())
        rest()
    end
end)
local n = 0
while true do
    n = n + 1
    if n > 10 then break end
end
--@ LOOP-NO-WAIT good server.js
setImmediate(async () => {
  while (true) { await new Promise((r) => setTimeout(r, 1000)) }
})

--@ SERVER-FRAME-LOOP bad server.lua
CreateThread(function()
    while true do --!
        Wait(0)
        for _, id in ipairs(GetPlayers()) do print(id) end
    end
end)
--@ SERVER-FRAME-LOOP bad server.js
setTick(() => { console.log(GetNumPlayerIndices()) }) //!
--@ SERVER-FRAME-LOOP good server.lua
CreateThread(function()
    while true do
        Wait(1000)
        for _, id in ipairs(GetPlayers()) do print(id) end
    end
end)

--@ CLIENT-IDLE-LOOP bad client.lua
CreateThread(function()
    while true do --!
        Wait(0)
        if IsEntityDead(PlayerPedId()) then print('dead') end
    end
end)
--@ CLIENT-IDLE-LOOP bad client.lua
local spot = vector3(1.0, 2.0, 3.0)
CreateThread(function()
    while true do --!
        Wait(0)
        if #(GetEntityCoords(PlayerPedId()) - spot) < 20.0 then
            DrawMarker(1, spot.x, spot.y, spot.z, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 255, 0, 0, 90, false, false, 2, false, nil, nil, false)
        end
    end
end)
--@ CLIENT-IDLE-LOOP good client.lua
local spot = vector3(1.0, 2.0, 3.0)
CreateThread(function()
    while true do
        local sleep = 1000
        if #(GetEntityCoords(PlayerPedId()) - spot) < 20.0 then
            sleep = 0
            DrawMarker(1, spot.x, spot.y, spot.z, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 255, 0, 0, 90, false, false, 2, false, nil, nil, false)
        end
        Wait(sleep)
    end
end)
--@ CLIENT-IDLE-LOOP good client.lua
CreateThread(function()
    while true do
        Wait(0)
        HideHudComponentThisFrame(3)
    end
end)

--@ NET-EVENT-IN-LOOP bad client.lua
CreateThread(function()
    while true do
        Wait(0)
        TriggerServerEvent('case:position', GetEntityCoords(PlayerPedId())) --!
    end
end)
--@ + server.lua
RegisterNetEvent('case:position', function(at) print(at) end)
--@ NET-EVENT-IN-LOOP good client.lua
CreateThread(function()
    while true do
        Wait(0)
        if IsControlJustPressed(0, 38) then TriggerServerEvent('case:pressed') end
    end
end)
--@ + server.lua
RegisterNetEvent('case:pressed', function() print(source) end)

--@ EXPORT-DOT bad server.lua
print(exports.ox_inventory.GetItem(1, 'water')) --!
print(exports['my-bank'].getBalance(1)) --!
--@ EXPORT-DOT good server.lua
print(exports.ox_inventory:GetItem(1, 'water'))
print(exports.ox_inventory.GetItem(nil, 1, 'water'))
local inv = exports.ox_inventory
print(inv:GetItem(1, 'water'))

--@ EXPORT-NIL bad server.lua
exports('buy', function(item)
    if not item then
        return nil, 'no item' --!
    end
    return true, nil, item
end)
--@ EXPORT-NIL good server.lua
exports('buy', function(item)
    if not item then return false, 'no item' end
    local function inner() return nil, 'stays inside' end
    print(inner())
    return true, item
end)

--@ LATE-GLOBAL bad server_a.lua
Wait(500)
Prices = { bread = 5 }
--@ + server_b.lua
print(Prices.bread) --!
--@ LATE-GLOBAL good server_a.lua
Prices = { bread = 5 }
Wait(500)
Ready = true
--@ + server_b.lua
print(Prices.bread)
RegisterCommand('ready', function() print(Ready) end, true)

--@ CRON bad server.lua
lib.cron.new('0 6 * *', function() end) --!
lib.cron.new('0 6 */2 * *', function() end) --!
lib.cron.new('0 6 * * 0', function() end) --!
lib.cron.new('0 6 * * 1-5', function() end) --!
lib.cron.new('0 6 * * mon,wed', function() end) --!
lib.cron.new('0 6 L * *', function() end) --!
--@ + manifest
shared_script '@ox_lib/init.lua'
--@ CRON good server.lua
lib.cron.new('*/15 6 * * mon-fri', function() end)
lib.cron.new('0 */2 1,15 * *', function() end)
--@ + manifest
shared_script '@ox_lib/init.lua'

--@ CALLBACK-TYPE bad server.lua
exports('later', function(cb)
    if type(cb) == 'function' then cb(1) end --!
end)
--@ CALLBACK-TYPE good server.lua
exports('later', function(cb)
    if type(cb) == 'function' or type(cb) == 'table' then cb(1) end
end)
local function run(cb)
    if type(cb) == 'function' then cb(1) end
end
run(print)

--@ REQUIRE bad server.lua
local shop = require 'server.shop' --!
print(shop)
--@ REQUIRE good server.lua
local shop = require 'server.shop'
print(shop)
--@ + manifest
shared_script '@ox_lib/init.lua'
--@ REQUIRE good client.lua
local glm = require 'glm'
print(glm.up())

--@ GONE bad server.lua
local t = { 1, 2 }
print(table.getn(t)) --!
print(unpack(t)) --!
setfenv(1, {}) --!
--@ GONE good server.lua
local t = { 1, 2 }
print(#t, table.unpack(t))
--@ GONE good server.lua
unpack = unpack or table.unpack
print(unpack({ 1 }))

--@ SANDBOX bad server.lua
os.execute('dir') --!
--@ SANDBOX bad client.lua
print(os.time()) --!
--@ SANDBOX good server.lua
print(os.time(), os.date())
--@ SANDBOX good shared.lua
Now = os and os.time or GetCloudTimeAsInt

--@ XOR bad server.lua
local size = 4
size ^= 2 --!
print(size)
--@ XOR good server.lua
local size = 4
size = size ^ 2
size += 1
print(size)

--@ CLEANUP bad client.lua
local bench = CreateObject(`prop_bench_01a`, 1.0, 2.0, 3.0, false, false, false) --!
FreezeEntityPosition(bench, true)
--@ CLEANUP good client.lua
local blip = AddBlipForCoord(1.0, 2.0, 3.0)  -- the game removes blips with their resource
SetBlipSprite(blip, 52)
--@ CLEANUP good client.lua
local bench = CreateObject(`prop_bench_01a`, 1.0, 2.0, 3.0, false, false, false)
FreezeEntityPosition(bench, true)
AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then DeleteEntity(bench) end
end)

--@ CLEANUP-NAME bad server.lua
AddEventHandler('onResourceStop', function() --!
    print('bye')
end)
--@ CLEANUP-NAME good server.lua
AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    print('bye')
end)

--@ LOAD-TIMEOUT bad client.lua
local function load(model)
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end --!
end
RegisterCommand('car', function(_, args) load(args[1]) end, false)
--@ LOAD-TIMEOUT good client.lua
local function load(model)
    if not IsModelInCdimage(model) then return false end
    RequestModel(model)
    while not HasModelLoaded(model) do Wait(0) end
    return true
end
RegisterCommand('car', function(_, args) print(load(args[1])) end, false)

--@ CONTROL-TIMEOUT bad client.lua
local function take(entity)
    while not NetworkHasControlOfEntity(entity) do --!
        NetworkRequestControlOfEntity(entity)
        Wait(0)
    end
end
RegisterCommand('take', function() take(GetVehiclePedIsIn(PlayerPedId(), false)) end, false)
--@ CONTROL-TIMEOUT good client.lua
local function take(entity)
    local stop = GetGameTimer() + 1000
    while not NetworkHasControlOfEntity(entity) and GetGameTimer() < stop do
        NetworkRequestControlOfEntity(entity)
        Wait(0)
    end
    return NetworkHasControlOfEntity(entity)
end
RegisterCommand('take', function() print(take(GetVehiclePedIsIn(PlayerPedId(), false))) end, false)

--@ SERVER-ENTITY-WAIT bad server.lua
RegisterCommand('car', function(src)
    local car = CreateVehicle('adder', 1.0, 2.0, 3.0, 90.0, true, true)
    SetPedIntoVehicle(GetPlayerPed(src), car, -1) --!
end, true)
--@ SERVER-ENTITY-WAIT good server.lua
RegisterCommand('plate', function()
    local car = CreateVehicle('adder', 1.0, 2.0, 3.0, 90.0, true, true)
    SetVehicleNumberPlateText(car, 'MINE') -- goes to the client that makes it
    SetEntityHeading(car, 10.0)
end, true)
--@ SERVER-ENTITY-WAIT good server.lua
RegisterCommand('car', function(src)
    local car = CreateVehicle('adder', 1.0, 2.0, 3.0, 90.0, true, true)
    local stop = GetGameTimer() + 5000
    while not DoesEntityExist(car) and GetGameTimer() < stop do Wait(0) end
    SetPedIntoVehicle(GetPlayerPed(src), car, -1)
end, true)
RegisterCommand('guard', function()
    local ped = CreatePed(4, 's_m_y_cop_01', 1.0, 2.0, 3.0, 90.0, true, true)
    print(NetworkGetNetworkIdFromEntity(ped))
end, true)

--@ OLD-WAY bad client.lua
local ESX
TriggerEvent('esx:getSharedObject', function(obj) ESX = obj end) --!
print(ESX, GetPlayerPed(-1)) --!
--@ OLD-WAY good client.lua
local ESX = exports.es_extended:getSharedObject()
print(ESX, PlayerPedId())
--@ GONE bad server.lua
local QBCore
TriggerEvent('QBCore:GetObject', function(obj) QBCore = obj end) --!
local Price = {}
Price.__index = Price
local rank = setmetatable({}, { __lt = function(a, b) return a.n < b.n end }) --!
print(QBCore, rank)
--@ GONE good server.lua
print(setmetatable({}, { __lt = function(a, b) return a.n < b.n end, __le = function(a, b) return a.n <= b.n end }))

--@ PCALL-EARLY bad client.lua
local ok = pcall(exports.core.Open, 1) --!
print(ok)
--@ PCALL-EARLY good client.lua
local ok = pcall(function() return exports.core:Open(1) end)
print(ok, pcall(print, 1))

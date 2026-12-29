-- Correct code that rules used to misread, next to the mistake it looks like. Read by tests/test_lint.py, format as in fixtures/lint.

--@ BOOL-COMPARE bad client.lua
local _, hit = GetShapeTestResult(StartShapeTestRay(0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1, 0, 7))
if hit == true then print('hit') end --!
if hit == true or GetGameTimer() == 1 then print('hit') end --!
--@ BOOL-COMPARE good client.lua
local _, hit = GetShapeTestResult(StartShapeTestRay(0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1, 0, 7))
if hit == 1 or hit == true then print('hit') end
if hit ~= 1 and hit ~= true then print('nothing') end
if GetGameTimer() > 5 and (hit == true or hit == 1) then print('hit') end

--@ LOOP-NO-WAIT bad client.lua
local ped = PlayerPedId()
while IsEntityDead(ped) do --!
    ped = PlayerPedId()
end
--@ LOOP-NO-WAIT good client.lua
local blip = GetFirstBlipInfoId(280)
while DoesBlipExist(blip) do
    SetBlipAsShortRange(blip, true)
    blip = GetNextBlipInfoId(280)
end
local slot = 0
while IsVehicleExtraTurnedOn(1, slot) do slot = slot + 1 end
while IsVehicleExtraTurnedOn(1, slot) do slot += 1 end
local list, at = { 'a', 'b' }, 1
local name = list[at]
while IsModelInCdimage(name) do
    at = at + 1
    name = list[at]
end

--@ CLIENT-IDLE-LOOP bad client.lua
local health = 0
CreateThread(function()
    while true do --!
        Wait(0)
        health = GetEntityHealth(PlayerPedId())
    end
end)
RegisterCommand('health', function() print(health) end, false)
--@ CLIENT-IDLE-LOOP good client.lua
local before = 0
CreateThread(function()
    while true do
        Wait(0)
        before = GetEntityHealth(PlayerPedId())
    end
end)
local function lost() return before - GetEntityHealth(PlayerPedId()) end
AddEventHandler('gameEventTriggered', function(name)
    if name == 'CEventNetworkEntityDamage' then print(lost()) end
end)

--@ UNKNOWN-GLOBAL bad client.lua
if Crews then
    CreateThread(function()
        Teams.start() --!
        Teams.stop()
    end)
end
--@ UNKNOWN-GLOBAL bad client.lua
Crews = {}
if Crews then Teams.start() end --!
--@ UNKNOWN-GLOBAL good client.lua
Crews = {}
if Crews then Crews.start = function() end end
if Extra then Extra.start() end

--@ EXPORT-NIL bad server.lua
local function write(amount)
    if amount < 0 then return nil, 'negative' end
    return { amount = amount }
end
exports('bill', function(player, amount)
    if not player then return nil, 'no player' end --!
    return write(amount)
end)
--@ EXPORT-NIL good server.lua
local function write(amount)
    if amount < 0 then return false, 'negative' end
    return { amount = amount }
end
exports('bill', function(player, amount)
    if not player then return end
    local bill, why = write(amount)
    if not bill then return false, why end
    return bill
end)

--@ CLEANUP bad client.lua
local function bench(at)
    local prop = CreateObject(`prop_bench_01a`, at.x, at.y, at.z, false, false, false) --!
    return prop
end
local seat = bench(vector3(1.0, 2.0, 3.0))
FreezeEntityPosition(seat, true)
--@ CLEANUP good client.lua
exports('bench', function(at)
    local prop = CreateObject(`prop_bench_01a`, at.x, at.y, at.z, false, false, false)
    return prop
end)
RegisterNetEvent('case:car', function(model)
    local ped = PlayerPedId()
    local car = CreateVehicle(model, GetEntityCoords(ped), 0.0, true, false)
    TaskWarpPedIntoVehicle(ped, car, -1)
    local seat = { ped = ped }
    function seat:left() return GetVehiclePedIsIn(self.ped, false) == 0 end
    seat:left()
end)

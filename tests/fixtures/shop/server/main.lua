local money = {}
AddEventHandler('playerJoining', function() money[source] = 10 end)
AddEventHandler('playerDropped', function() money[source] = nil end)
RegisterNetEvent('shop:buy', function(item, n)
  local src = source
  local price = Config.price[item]
  if not price or math.type(n) ~= 'integer' or n < 1 or n > 100 then return DropPlayer(src, 'bad request') end
  local ped = GetPlayerPed(src)
  if #(GetEntityCoords(ped) - Config.pos) > 5.0 then return TriggerClientEvent('shop:denied', src, 'far') end
  if money[src] < price * n then return TriggerClientEvent('shop:denied', src, 'money') end
  money[src] = money[src] - price * n
  Player(src).state:set('money', money[src], true)
  TriggerClientEvent('shop:bought', src, item, n)
end)
exports('getMoney', function(src) return money[src], 'usd' end)
exports('slow', function() Wait(300) return 'done' end)
RegisterCommand('car', function(src, args)
  local v = CreateVehicle(joaat(args[1] or 'adder'), GetEntityCoords(GetPlayerPed(src)), 90.0, true, true)
  while not DoesEntityExist(v) do Wait(0) end
  Entity(v).state.owner = src
  print('spawned', GetEntityModel(v), src)
end, true)
CreateThread(function() while true do Wait(1000) end end)

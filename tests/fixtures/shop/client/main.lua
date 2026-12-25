local open = false
RegisterNetEvent('shop:bought', function(item, n) SendNUIMessage({ action = 'bought', item = item, n = n }) end)
RegisterNetEvent('shop:denied', function(why) BeginTextCommandThefeedPost('STRING') AddTextComponentSubstringPlayerName(why) EndTextCommandThefeedPostTicker(false, true) end)
RegisterNUICallback('buy', function(d, cb) TriggerServerEvent('shop:buy', d.item, d.n) cb({ ok = true }) end)
AddStateBagChangeHandler('money', nil, function(bag, key, value) LastMoney = value LastPlayer = GetPlayerFromStateBagName(bag) end)
CreateThread(function()
  while true do
    local d = #(GetEntityCoords(PlayerPedId()) - Config.pos)
    if d < 3.0 and IsControlJustPressed(0, 38) then open = true SetNuiFocus(true, true) SendNUIMessage({ action = 'open' }) end
    Wait(d < 20.0 and 0 or 500)
  end
end)
RegisterNUICallback('close', function(_, cb) open = false SetNuiFocus(false, false) cb({}) end)

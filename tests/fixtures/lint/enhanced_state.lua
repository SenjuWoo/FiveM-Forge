What GTA V Enhanced cannot do today: rules made from the table enhanced-breaks. The invented names say what each case is about.

--@ ENH-GLOBAL bad client.lua enhanced
local global = { speed = 2 } --!
print(json.encode(global)) --!
--@ ENH-GLOBAL bad client.lua enhanced
local t = {}
t.global = 5 --!
print(t['global'])
--@ ENH-GLOBAL good client.lua enhanced
-- global settings
local settings = { ['global'] = 5 }
print('global', settings['global'])
--@ ENH-MINIMAP-OVERLAY bad client.lua enhanced
local overlay = AddMinimapOverlay('signs.gfx') --!
print(overlay)
--@ ENH-DISCORD bad client.lua enhanced
SetRichPresence('in the city') --!
--@ ENH-TEXTCHAT bad client.lua enhanced
SetTextChatEnabled(false) --!
--@ ENH-FALL-HEIGHT bad client.lua enhanced
SetPlayerKillFallHeight(PlayerId(), 80.0) --!
--@ ENH-FALL-HEIGHT good client.lua enhanced
local height = GetEntityHeightAboveGround(PlayerPedId())
print(height)
--@ ENH-DOORS-LOCKED bad server.lua enhanced
local car = CreateVehicleServerSetter(`sultan`, 'automobile', 1.0, 2.0, 30.0, 0.0)
SetVehicleDoorsLocked(car, 2) --!
--@ ENH-DOORS-LOCKED good client.lua enhanced
SetVehicleDoorsLocked(GetVehiclePedIsIn(PlayerPedId(), false), 2)
--@ ENH-HTTP bad server.lua enhanced
PerformHttpRequest('https://example.com/a', function(status, body) print(status, body) end)
PerformHttpRequest('https://example.com/b', function(status, body) print(status, body) end) --!
--@ ENH-HTTP good server.lua enhanced
PerformHttpRequest('https://example.com/a', function(status, body)
    PerformHttpRequest('https://example.com/b', function(again, more) print(status, body, again, more) end)
end)

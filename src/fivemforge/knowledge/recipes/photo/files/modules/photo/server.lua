-- The camera is only a view of one player; the server says who may use it.
RegisterCommand(Config.Photo.command, function(src)
    if src == 0 or not Guard.allow(src, 'photo', 1, 3) or not Framework.charId(src) then return end
    local ok, why = Can.check(src, Config.Photo.needs)
    if ok and GetEntityHealth(GetPlayerPed(src)) <= 0 then ok, why = false, locale('photo_not_now') end
    if not ok then return TriggerClientEvent('ox_lib:notify', src, { description = why, type = 'error' }) end
    TriggerClientEvent('{{name}}:photo', src)
end, false)

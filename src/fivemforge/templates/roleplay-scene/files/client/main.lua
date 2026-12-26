local asked ---@type integer? until when the question can be answered
local playing ---@type integer? key of the scene on this client

---@param text string
local function notify(text)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandThefeedPostTicker(false, false)
end

RegisterNetEvent('{{name}}:told', function(key, ...) notify(locale(key, ...)) end)

RegisterNetEvent('{{name}}:asked', function(name, scene, role)
    asked = GetGameTimer() + Config.AskSeconds * 1000
    AddTextEntry('{{ident}}_ask', locale('ask', name, locale('scene_' .. scene), locale('role_' .. role), ('~INPUT_%08X~'):format(joaat('+{{ident}}_yes') & 0xFFFFFFFF)))
    BeginTextCommandDisplayHelp('{{ident}}_ask')
    EndTextCommandDisplayHelp(0, false, true, Config.AskSeconds * 1000)
end)

RegisterNetEvent('{{name}}:play', function(key, name, origin, cast)
    playing, asked = key, nil
    ClearHelp(true)
    Stage.play(name, origin, cast, function() TriggerServerEvent('{{name}}:leave') end)
end)

RegisterNetEvent('{{name}}:stop', function(key)
    if key ~= playing then return end
    playing = nil
    Stage.stop()
end)

RegisterCommand('+{{ident}}_yes', function()
    if not asked or GetGameTimer() > asked then return end
    asked = nil
    ClearHelp(true)
    if IsPedInAnyVehicle(PlayerPedId(), true) or IsPedDeadOrDying(PlayerPedId(), true) then return notify(locale('not_now')) end
    TriggerServerEvent('{{name}}:yes')
end, false)
RegisterCommand('-{{ident}}_yes', function() end, false)
RegisterKeyMapping('+{{ident}}_yes', locale('key_yes'), 'keyboard', Config.AcceptKey)

RegisterCommand('{{ident}}_stop', function()
    if Stage.role() then TriggerServerEvent('{{name}}:leave') end
end, false)
RegisterKeyMapping('{{ident}}_stop', locale('key_stop'), 'keyboard', Config.CancelKey)

TriggerEvent('chat:addSuggestion', '/' .. Config.Command, locale('command_help'), {
    { name = locale('command_scene'), help = locale('command_scene_help') },
    { name = 'alone', help = locale('command_alone_help') },
})

exports('role', Stage.role)
exports('running', Stage.running)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    Stage.stop()
    TriggerEvent('chat:removeSuggestion', '/' .. Config.Command)
end)

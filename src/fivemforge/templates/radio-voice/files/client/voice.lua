-- Keys, animation and clicks on Enhanced. On Legacy pma-voice does this.
if not IsGameEnhancedVersion() then return end

local DICT <const>, ANIM <const> = 'random@arrests', 'generic_radio_enter'
local onAir = false -- the server has opened the radio for this player

---@return boolean
local function dead()
    return IsEntityDead(cache.ped) or LocalPlayer.state.isDead == true
end

lib.addKeybind({
    name = '{{ident}}_talk',
    description = locale('key_talk'),
    defaultKey = Config.Keys.talk,
    onPressed = function()
        if (LocalPlayer.state.radioChannel or 0) ~= 0 and not dead() then TriggerServerEvent('{{name}}:talk', true) end
    end,
    onReleased = function() TriggerServerEvent('{{name}}:talk', false) end,
})

---Somebody on the same channel started or stopped to speak.
RegisterNetEvent('{{name}}:onAir', function(who, on)
    PlaySoundFrontend(-1, on and 'Start_Squelch' or 'End_Squelch', 'CB_RADIO_SFX', true)
    if who ~= cache.serverId then return end

    onAir = on
    LocalPlayer.state:set('radioActive', on, false)
    TriggerEvent('pma-voice:radioActive', on) -- a HUD made for pma-voice listens to this one
    if not on then return end

    local ped = cache.ped
    lib.requestAnimDict(DICT)
    TaskPlayAnim(ped, DICT, ANIM, 8.0, 2.0, -1, 50, 0.0, false, false, false) -- 50: upper body only, repeated
    RemoveAnimDict(DICT)
    while onAir and not dead() do Wait(100) end
    StopAnimTask(ped, DICT, ANIM, 3.0)
    if onAir then TriggerServerEvent('{{name}}:talk', false) end
end)

if Config.Ranges then
    lib.addKeybind({
        name = '{{ident}}_range',
        description = locale('key_range'),
        defaultKey = Config.Keys.range,
        onPressed = function()
            local now = LocalPlayer.state.proximity
            local index = (now and now.index or 0) % #Config.Ranges + 1
            TriggerServerEvent('{{name}}:range', index)
            TriggerEvent('pma-voice:setTalkingMode', index)
            lib.notify({ id = '{{ident}}_range', description = Config.Ranges[index].name, duration = 1500 })
        end,
    })

    CreateThread(function()
        while not NetworkIsPlayerActive(PlayerId()) do Wait(200) end
        TriggerServerEvent('{{name}}:ready')
    end)
end

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() and onAir then StopAnimTask(cache.ped, DICT, ANIM, 3.0) end
end)

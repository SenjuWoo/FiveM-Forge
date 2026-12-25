---@param channel integer 0 switches the radio off
local function tune(channel)
    local done = lib.callback.await('{{name}}:tune', false, channel)
    lib.notify({
        type = done and 'success' or 'error',
        description = not done and locale('refused') or channel == 0 and locale('switched_off') or locale('tuned', channel),
    })
end

local function open()
    if IsEntityDead(cache.ped) or LocalPlayer.state.isDead then return end

    local radio = lib.callback.await('{{name}}:open', false)
    if not radio then return lib.notify({ type = 'error', description = locale('no_radio') }) end

    local options = {}
    for i, entry in ipairs(radio.channels) do
        options[i] = {
            title = entry.label,
            description = locale('channel', entry.channel),
            icon = 'fa-solid fa-walkie-talkie',
            disabled = entry.channel == radio.current,
            onSelect = function() tune(entry.channel) end,
        }
    end
    options[#options + 1] = {
        title = locale('other'),
        icon = 'fa-solid fa-keyboard',
        onSelect = function()
            local answer = lib.inputDialog(locale('title'), {
                { type = 'number', label = locale('number', radio.first, radio.last), min = radio.first, max = radio.last, required = true },
            })
            if answer then tune(answer[1]) end
        end,
    }
    if not IsGameEnhancedVersion() then -- Enhanced has no volume for single voices
        options[#options + 1] = {
            title = locale('volume'),
            icon = 'fa-solid fa-volume-high',
            onSelect = function()
                local answer = lib.inputDialog(locale('volume'), { { type = 'slider', label = '%', min = 5, max = 100, step = 5, default = 30 } })
                if answer then exports['pma-voice']:setRadioVolume(answer[1]) end
            end,
        }
    end
    if radio.current then
        options[#options + 1] = { title = locale('switch_off'), icon = 'fa-solid fa-power-off', onSelect = function() tune(0) end }
    end

    lib.registerContext({ id = '{{ident}}', title = radio.current and locale('title_on', radio.current) or locale('title'), options = options })
    lib.showContext('{{ident}}')
end

RegisterNetEvent('{{name}}:use', open)
if Config.Command then RegisterCommand(Config.Command, open, false) end

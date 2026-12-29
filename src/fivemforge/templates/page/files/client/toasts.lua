-- Messages, a progress bar, a key hint and an announcement for all other scripts. The page takes no focus, the game goes on.
local running ---@type { id: integer, stop: boolean }? the progress bar on screen
local bars = 0

---@class Toast
---@field text string
---@field title string?
---@field tone 'good'|'bad'|'warn'|'info'|nil
---@field icon string? a name from web/kit/icons.js; `fivemforge ui icons <word>` finds more
---@field image string? a file in web/ or nui://<resource>/<file>
---@field time integer? milliseconds
---@field quiet boolean? without a sound

---@param toast Toast|string
local function notify(toast)
    if type(toast) == 'string' then toast = { text = toast } end
    toast.time = toast.time or Config.Time
    Page.send('toast', toast)
end

---exports['{{name}}']:notify({ title = 'Garage', text = 'Your Blista is ready.', tone = 'good' })
exports('notify', notify)

---From a server script: TriggerClientEvent('{{name}}:notify', src, { text = 'Paid $200.', tone = 'good' }), and -1 for everybody
RegisterNetEvent('{{name}}:notify', notify)

---@param message { title: string, text: string?, time: integer? }
local function announce(message)
    Page.send('announce', { title = message.title, text = message.text, time = message.time or 8000 })
end
exports('announce', announce)
RegisterNetEvent('{{name}}:announce', announce)

---A key hint at the bottom while the player stands somewhere: prompt('E', 'Open the shop'), and prompt() takes it away.
---@param key string?
---@param text string?
exports('prompt', function(key, text)
    Page.send('prompt', key and { key = key, text = text } or {})
end)

---Waits until the bar is full. false when the player stopped it, died, or another bar runs.
---   if exports['{{name}}']:progress({ label = 'Repairing', seconds = 6, cancel = true }) then ... end
---What it is good for has to be decided by the server, which knows when it began.
---@param options { label: string, seconds: number, icon: string?, cancel: boolean?, still: boolean? } still: the player cannot walk
---@return boolean
exports('progress', function(options)
    if running then return false end
    bars = bars + 1
    local mine = { id = bars, stop = false }
    running = mine
    Page.send('progress', { label = options.label, icon = options.icon, time = options.seconds * 1000, cancel = options.cancel == true })

    local till, done = GetGameTimer() + options.seconds * 1000, true
    while GetGameTimer() < till do
        if options.still then DisableAllControlActions(0) EnableControlAction(0, 1, true) EnableControlAction(0, 2, true) end
        if mine.stop or IsPedDeadOrDying(PlayerPedId(), true) or options.cancel and (IsControlJustPressed(0, Config.CancelControl) or IsDisabledControlJustPressed(0, Config.CancelControl)) then
            done = false
            break
        end
        Wait(0)
    end
    running = nil
    Page.send('progress', { stop = true, done = done })
    return done
end)

---Stops the bar from another script.
exports('stopProgress', function()
    if running then running.stop = true end
end)

if Config.Demo then
    RegisterCommand('{{ident}}_demo', function()
        local me = exports[GetCurrentResourceName()]
        me:announce({ title = 'Welcome', text = 'The city is awake.' })
        for i, tone in ipairs({ 'good', 'bad', 'warn', 'info' }) do
            SetTimeout(i * 700, function() notify({ title = tone, text = 'This is what it looks like.', tone = tone }) end)
        end
        me:prompt('E', 'Open the shop')
        print(me:progress({ label = 'Repairing', icon = 'tool', seconds = 6, cancel = true }) and 'done' or 'stopped')
        me:prompt()
    end, false)
end

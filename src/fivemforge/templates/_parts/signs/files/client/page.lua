-- Opens and closes the page, owns the focus, and passes the controller on. Nothing else calls SetNuiFocus.
---@class Page
---@field open boolean
---@field ready boolean messages sent before the page listens are lost
---@field settings table what this player chose; the page changes it
---@field config table? what the page needs to know once, besides texts and settings
---@field started fun()? runs when the page listens, also after it was loaded again
Page = { open = false, ready = false }

local SETTINGS = 'settings'
local PAD = { -- control id: what the page does
    [187] = 'down',
    [188] = 'up',
    [189] = 'left',
    [190] = 'right',
    [201] = 'accept',
    [202] = 'back',
    [205] = 'previous',
    [206] = 'next',
}

local waiting ---@type table? what to open as soon as the page is ready
local onHide ---@type fun()?

Page.settings = json.decode(GetResourceKvpString(SETTINGS) or '{}') or {}
Page.settings.scale = Page.settings.scale or 1.0
Page.settings.calm = Page.settings.calm == true
Page.settings.language = Page.settings.language or Config.Locale

---@param action string
---@param data any
function Page.send(action, data)
    SendNUIMessage({ action = action, data = data })
end

---Closes the page when the player dies or opens the pause menu, and reads the controller while no keyboard is in use.
local function watch()
    while Page.open do
        if IsPedDeadOrDying(PlayerPedId(), true) or IsPauseMenuActive() then return Page.hide() end

        if not IsUsingKeyboard(2) then
            DisableAllControlActions(0)
            for control, key in pairs(PAD) do
                if IsDisabledControlJustPressed(2, control) then Page.send('pad', key) end
            end
        end
        Wait(0)
    end

    -- The key that closed the page would open the pause menu a moment later.
    local till = GetGameTimer() + 250
    while GetGameTimer() < till do
        DisableControlAction(0, 199, true)
        DisableControlAction(0, 200, true)
        Wait(0)
    end
end

---@param data any what the page gets with its `open` message
---@param hidden fun()? runs once when the page has closed, for whatever reason
---@return boolean shown false when it is open already or the pause menu is on screen
function Page.show(data, hidden)
    if Page.open or IsPauseMenuActive() then return false end

    Page.open, onHide = true, hidden
    SetNuiFocus(true, true)
    if Page.ready then Page.send('open', data) else waiting = data end
    CreateThread(watch)
    return true
end

function Page.hide()
    if not Page.open then return end

    Page.open, waiting = false, nil
    SetNuiFocus(false, false)
    Page.send('close')

    local hidden = onHide
    onHide = nil
    if hidden then hidden() end
end

RegisterNUICallback('ready', function(_, cb)
    cb({ sign = Config.Sign, languages = Config.Languages, settings = Page.settings, config = Page.config })
    Page.ready = true
    if Page.started then Page.started() end
    if waiting then
        Page.send('open', waiting)
        waiting = nil
    end
end)

RegisterNUICallback('settings', function(settings, cb)
    Page.settings = settings
    SetResourceKvp(SETTINGS, json.encode(settings))
    cb({})
end)

RegisterNUICallback('close', function(_, cb)
    cb({})
    Page.hide()
end)

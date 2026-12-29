-- Puts the page into every phone that is running, and opens it alone with a command when there is none.
-- The rest of the resource only knows App: App.onOpen, App.onClose, App.send, App.close.
---@class App
---@field open boolean
---@field phone string? the phone it is shown in, nil when it stands alone
App = { open = false }

local NAME = GetCurrentResourceName()
local PAGE = ('https://cfx-nui-%s/web/index.html'):format(NAME)
local ICON = ('https://cfx-nui-%s/web/icon.svg'):format(NAME)
local ID = NAME:gsub('[^%w]', '_')

local openers, closers = {}, {}
local shownIn ---@type string? the phone that has just opened the app

---@param fn fun(): any what it returns goes to the page as { action = 'open', data = ... }
function App.onOpen(fn) openers[#openers + 1] = fn end

---@param fn fun()
function App.onClose(fn) closers[#closers + 1] = fn end

-- One entry for each phone. `add` tells it about the app, `send` passes a message to the page, `remove` takes the app away.
-- Written after the documentation of each phone; where that says nothing, the comment says so.
---@class Phone
---@field add (fun(open: fun(), close: fun()): any, string?)?
---@field send fun(message: table)
---@field remove fun()?
---@field ready (fun(): boolean)?
---@field typing fun(on: boolean)?

---@type table<string, Phone>
local PHONES = {
    ['lb-phone'] = {
        add = function(open, close)
            return exports['lb-phone']:AddCustomApp({
                identifier = ID, name = Config.App.name, description = Config.App.about, developer = Config.App.maker, defaultApp = Config.App.installed,
                ui = NAME .. '/web/index.html', icon = ICON, game = Config.App.game, fixBlur = true, onOpen = open, onClose = close,
            })
        end,
        send = function(message) exports['lb-phone']:SendCustomAppMessage(ID, message) end,
        remove = function() exports['lb-phone']:RemoveCustomApp(ID) end,
    },
    gksphone = {
        add = function(open, close)
            return exports.gksphone:AddCustomApp({
                name = ID, appurl = PAGE, icons = ICON, description = Config.App.about, labelLangs = { en = Config.App.name }, onOpen = open, onClose = close,
            })
        end,
        send = function(message) exports.gksphone:NuiSendMessage(message) end,
        typing = function(on) exports.gksphone:InputChange(on) end,
    },
    ['qs-smartphone'] = {
        add = function()
            return exports['qs-smartphone']:addCustomApp({
                id = ID, label = Config.App.name, icon = ICON, category = Config.App.game and 'games' or 'social', creator = Config.App.maker, description = Config.App.about, sizeMb = 24, iframe = { url = PAGE },
            })
        end,
        send = function(message) SendNUIMessage({ inside = message }) end, -- no call for it in the documentation: our own page passes it on
    },
    yseries = {
        ready = function() return exports.yseries:GetDataLoaded() end,
        add = function(open, close)
            return exports.yseries:AddCustomApp({ key = ID, name = Config.App.name, ui = PAGE, icon = { yos = ICON, humanoid = ICON }, game = Config.App.game, onOpen = open, onClose = close })
        end,
        send = function(message) SendNUIMessage({ inside = message }) end, -- as above
    },
    ['17mov_Phone'] = {
        add = function()
            return exports['17mov_Phone']:AddApplication({ name = ID, label = Config.App.name, ui = PAGE, icon = ICON, iconBackground = Config.App.colour, resourceName = NAME })
        end,
        send = function(message) SendNUIMessage({ inside = message }) end, -- as above
    },
    npwd = { -- server/npwd.lua tells it about the app
        send = function(message) SendNUIMessage({ inside = message }) end, -- the frame is ours
    },
    ['src-phone'] = {
        add = function() return exports['src-phone']:registerApp({ apiVersion = 1, id = ID, name = Config.App.name, uiPage = PAGE, icon = ICON, permissions = {} }) end,
        send = function(message) SendNUIMessage({ inside = message }) end, -- as above
    },
}

-- What opens and closes ---------------------------------------------------------------------------------------------------

---@return any
local function opened()
    App.open = true
    local data
    for _, fn in ipairs(openers) do data = fn() or data end
    return data or {}
end

local function closed()
    if not App.open then return end
    App.open, App.phone = false, nil
    for _, fn in ipairs(closers) do fn() end
end

---Sends a message to the page, wherever it is shown.
---@param action string
---@param data any
function App.send(action, data)
    if App.phone then PHONES[App.phone].send({ action = action, data = data }) else Page.send(action, data) end
end

function App.close()
    if App.phone then closed() else Page.hide() end
end

---The page inside a phone has loaded: only now it can hear something. Not every phone says when it opens an app, but every page says this.
function Page.inside()
    App.phone = shownIn or App.phone
    if not App.phone then
        for name in pairs(PHONES) do
            if GetResourceState(name) == 'started' then App.phone = name end
        end
    end
    App.send('open', opened())
end

RegisterNUICallback('left', function(_, cb) -- the page inside a phone was taken away
    cb({})
    closed()
end)

RegisterNUICallback('typing', function(data, cb)
    cb({})
    local phone = App.phone and PHONES[App.phone]
    if phone and phone.typing then phone.typing(data.on == true) end
end)

RegisterCommand(Config.Command, function()
    if Page.open then return Page.hide() end
    if App.open then return end -- a phone shows it already
    Page.show(opened(), closed)
end, false)

-- Into the phones ---------------------------------------------------------------------------------------------------------

---@param name string
local function add(name)
    local phone = PHONES[name]
    if not phone or not phone.add then return end
    CreateThread(function()
        while GetResourceState(name) == 'starting' or GetResourceState(name) == 'started' and phone.ready and not phone.ready() do Wait(200) end
        if GetResourceState(name) ~= 'started' then return end
        Wait(500) -- its exports are there before it takes apps
        local ok, answer, problem = pcall(phone.add, function() shownIn = name end, function()
            shownIn = nil
            closed()
        end)
        if not ok or answer == false then print(('^3%s did not take the app: %s^7'):format(name, tostring(ok and problem or answer))) end
    end)
end

for name in pairs(PHONES) do
    if GetResourceState(name) == 'started' or GetResourceState(name) == 'starting' then add(name) end
end

AddEventHandler('onClientResourceStart', add) -- a phone that restarts has forgotten every app

AddEventHandler('onResourceStop', function(resource)
    if PHONES[resource] and App.phone == resource then closed() end
    if resource ~= NAME then return end
    for name, phone in pairs(PHONES) do
        if phone.remove and GetResourceState(name) == 'started' then pcall(phone.remove) end
    end
end)

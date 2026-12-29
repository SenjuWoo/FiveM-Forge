-- Tells every phone that runs here about the app. The page is web/phone/index.html; the phone shows it in a frame.
local config <const> = Config.PhoneApp
local HERE <const> = GetCurrentResourceName()
local ORIGIN <const> = 'https://cfx-nui-' .. HERE
local PAGE <const> = ORIGIN .. '/web/phone/index.html'
local ICON <const> = ORIGIN .. '/' .. config.icon

-- gksphone is told by the server, see server.lua.
local PHONES <const> = {
    ['lb-phone'] = {
        add = function()
            return exports['lb-phone']:AddCustomApp({
                identifier = config.id, name = config.name, description = config.description, developer = config.name, defaultApp = config.installed,
                size = 2048, ui = HERE .. '/web/phone/index.html', icon = ICON, fixBlur = true,
            })
        end,
        remove = function() exports['lb-phone']:RemoveCustomApp(config.id) end,
    },
    ['qs-smartphone'] = { -- takes the app away by itself when this resource stops
        add = function()
            return exports['qs-smartphone']:addCustomApp({
                id = config.id, label = config.name, icon = ICON, category = 'Utilities', creator = config.name, description = config.description,
                appStoreOnly = not config.installed, sizeMb = 2, iframe = { url = PAGE },
                custom = { enabled = true, bridge = { enabled = true, allowedOrigins = { ORIGIN } } },
            })
        end,
    },
    yseries = {
        add = function() return exports.yseries:AddCustomApp({ key = config.id, name = config.name, defaultApp = config.installed, ui = PAGE, icon = ICON }) end,
        remove = function() exports.yseries:RemoveCustomApp(config.id) end,
    },
    ['17mov_Phone'] = {
        add = function()
            return exports['17mov_Phone']:AddApplication({
                name = config.id, label = config.name, ui = PAGE, icon = ICON, iconBackground = '#1b2a33', default = false, preInstalled = config.installed,
                resourceName = HERE, rating = 5.0,
            })
        end,
        remove = function() exports['17mov_Phone']:RemoveApplication({ name = config.id, resourceName = HERE }) end,
    },
}

---@param name string
local function add(name)
    CreateThread(function()
        Wait(1000) -- the exports of a phone come a moment after its start
        if GetResourceState(name) ~= 'started' then return end
        local ran, ok, why = pcall(PHONES[name].add)
        if not ran or ok == false then print(('^3%s did not take the app: %s^7'):format(name, ran and why or ok)) end
    end)
end

for name in pairs(PHONES) do
    if GetResourceState(name) == 'started' then add(name) end
end
AddEventHandler('onClientResourceStart', function(name)
    if PHONES[name] then add(name) end
end)
AddEventHandler('onResourceStop', function(name)
    if name ~= HERE then return end
    for phone, entry in pairs(PHONES) do
        if entry.remove and GetResourceState(phone) == 'started' then pcall(entry.remove) end
    end
end)

RegisterNUICallback('phone', function(data, cb) cb(lib.callback.await('{{name}}:phone', false, data.tab) or false) end)
RegisterNUICallback('phonePick', function(data, cb) cb(lib.callback.await('{{name}}:phonePick', false, data.id, data.value) or false) end)

RegisterNetEvent('{{name}}:phoneOpen', function() Page.show({ view = 'phone' }) end)

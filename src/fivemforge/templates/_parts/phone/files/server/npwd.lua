-- NPWD hears about an app on the server and runs dist/web/app.js, which shows the page. All other phones: client/phone.lua.
---@param phone string
local function add(phone)
    if phone ~= 'npwd' then return end
    SetTimeout(500, function() -- its exports are there before it takes apps
        if GetResourceState(phone) ~= 'started' then return end
        local name = GetCurrentResourceName()
        local ok, problem = pcall(function()
            exports.npwd:RegisterExternalApp({ id = name:gsub('[^%w]', '_'), resourceName = name, name = Config.App.name })
        end)
        if not ok then print(('^3npwd did not take the app: %s^7'):format(problem)) end
    end)
end

if GetResourceState('npwd') == 'started' then add('npwd') end
AddEventHandler('onResourceStart', add) -- it came later, or restarted and has forgotten every app

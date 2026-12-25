--[[
    The server decides when a character is loaded and tells the client, so these events are the same on every
    framework:
        {{name}}:client:loaded (charId)     {{name}}:client:unloaded ()
--@if job=yes
        {{name}}:client:job (job)           nil when the character lost it (ox_core, ND_Core)
--@end
]]
local charId

RegisterNetEvent('{{name}}:client:loaded', function(id) charId = id end)
RegisterNetEvent('{{name}}:client:unloaded', function() charId = nil end)

---@return string? charId nil while no character is loaded
function Bridge.charId() return charId end

---@return boolean
function Bridge.isLoaded() return charId ~= nil end
--@if notify=yes

local function feed(message)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(message)
    EndTextCommandThefeedPostTicker(false, true)
end

RegisterNetEvent('{{name}}:client:notify', feed)

---@param message string
---@param kind 'info'|'success'|'error'|nil
function Bridge.notify(message, kind)
    kind = kind or 'info'
    if Bridge.framework == 'esx' then
        TriggerEvent('esx:showNotification', message, kind)
    elseif Bridge.framework == 'qb' then
        TriggerEvent('QBCore:Notify', message, kind == 'info' and 'primary' or kind)
    elseif Bridge.framework == 'qbx' then
        exports.qbx_core:Notify(message, kind)
--@if vrp=yes
    elseif Bridge.framework == 'standalone' or Bridge.framework == 'vrp' then
--@else
    elseif Bridge.framework == 'standalone' then
--@end
        feed(message)
    else
        TriggerEvent('ox_lib:notify', { description = message, type = kind })
    end
end
--@end

--@if vrp=yes
---@return 'esx'|'qb'|'qbx'|'ox'|'nd'|'vrp'|'standalone'
--@else
---@return 'esx'|'qb'|'qbx'|'ox'|'nd'|'standalone'
--@end
function Bridge.getFramework() return Bridge.framework end

for name, fn in pairs(Bridge) do
    if type(fn) == 'function' then exports(name, fn) end
end

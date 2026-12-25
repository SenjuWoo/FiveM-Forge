---@type BridgeScript[]
local scripts = {
    { 'okokNotify', function(src, message, kind) TriggerClientEvent('okokNotify:Alert', src, '', message, 5000, kind, false) end },
    { 'esx_notify', builtin = true, function(src, message, kind) TriggerClientEvent('ESX:Notify', src, kind, 5000, message) end },
    { 'ox_lib', builtin = true, function(src, message, kind)
        TriggerClientEvent('ox_lib:notify', src, { description = message, type = kind })
    end },
    { 'qb-core', builtin = true, function(src, message, kind)
        TriggerClientEvent('QBCore:Notify', src, message, kind == 'info' and 'primary' or kind)
    end },
}

---@param src integer
---@param message string
---@param kind 'info'|'success'|'error'|nil
function Bridge.notify(src, message, kind)
    if not Bridge.call('notify', scripts, src, message, kind or 'info') then TriggerClientEvent('{{name}}:bridge:notify', src, message) end
end

-- Requests with an answer, plain events and items that can be used.
local handlers, usable = {}, {}

function Kit.OnRequest(name, fn)
    handlers[name] = fn
end

RegisterNetEvent('kit:request', function(name, id, ...)
    local src = source
    local fn = handlers[name]
    if not fn then return end
    TriggerClientEvent('kit:answer', src, id, pcall(fn, src, ...))
end)

function Kit.UsableItem(item, fn)
    usable[item] = { run = fn, since = os.time() }
end

RegisterNetEvent('kit:use', function(slot)
    local src = source
    local item = Kit.ItemInSlot(src, slot)
    if not item then return end
    usable[item.name].run(src, item)
end)

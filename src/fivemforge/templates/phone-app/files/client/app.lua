-- Carries what the page asks to the server and the answer back, and shows what the server sends on its own.
local waiting, last = {}, 0 ---@type table<integer, promise>, integer

RegisterNUICallback('ask', function(data, cb)
    last = last + 1
    local id, answer = last, promise.new()
    waiting[id] = answer
    TriggerServerEvent('{{name}}:ask', id, data.what, data.data)
    SetTimeout(8000, function()
        if waiting[id] then
            waiting[id] = nil
            answer:resolve({ problem = 'no_answer' })
        end
    end)
    cb(Citizen.Await(answer))
end)

RegisterNetEvent('{{name}}:answer', function(id, value)
    local answer = waiting[id]
    waiting[id] = nil
    if answer then answer:resolve(value) end
end)

---@param action string
---@param data any for the page, when it is open
---@param note string? else shown at the edge of the screen
RegisterNetEvent('{{name}}:push', function(action, data, note)
    if App.open then return App.send(action, data) end
    if not note then return end
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(note)
    EndTextCommandThefeedPostTicker(false, true)
end)

App.onOpen(function()
--@if content=chat
    return { rooms = Config.Rooms }
--@else if content=shop
    return { goods = Config.Goods, categories = Config.Categories, fee = Config.Fee, most = Config.Most }
--@else
    return { interests = Config.Interests }
--@end
end)

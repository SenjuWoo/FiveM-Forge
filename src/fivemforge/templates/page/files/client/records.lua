-- Asks the server and hands the answers to the page. Who may read and write is decided there.
local waiting, last = {}, 0 ---@type table<integer, promise>, integer

---@param what string
---@param ... any
---@return any answer nil after ten seconds
local function ask(what, ...)
    last = last + 1
    local id, answer = last, promise.new()
    waiting[id] = answer
    TriggerServerEvent('{{name}}:ask', id, what, ...)
    SetTimeout(10000, function()
        if waiting[id] then
            waiting[id] = nil
            answer:resolve(nil)
        end
    end)
    return Citizen.Await(answer)
end

RegisterNetEvent('{{name}}:answer', function(id, value)
    local answer = waiting[id]
    waiting[id] = nil
    if answer then answer:resolve(value) end
end)

RegisterCommand(Config.Command, function()
    if Page.open then return Page.hide() end
    if IsPedDeadOrDying(PlayerPedId(), true) then return end

    local start = ask('start')
    if not start then return end
    if start.refused then
        BeginTextCommandThefeedPost('STRING')
        AddTextComponentSubstringPlayerName(locale('no_access'))
        EndTextCommandThefeedPostTicker(false, false)
        return
    end
    Page.show({ sections = Config.Sections, counts = start.counts, me = start.me, delete = start.delete })
end, false)
RegisterKeyMapping(Config.Command, locale('key_name'), 'keyboard', Config.Key)

for _, what in ipairs({ 'list', 'read', 'write', 'delete' }) do
    RegisterNUICallback(what, function(data, cb)
        cb(ask(what, data) or { problem = 'no_answer' })
    end)
end

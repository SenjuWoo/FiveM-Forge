-- Carries the questions of the page to the server and the answers back. Rounds, scores and duels are decided there.
local waiting, last = {}, 0 ---@type table<integer, promise>, integer

local shown = {} ---@type { id: string, icon: string }[]
for id, game in pairs(Config.Games) do shown[#shown + 1] = { id = id, icon = game.icon } end
table.sort(shown, function(a, b) return Config.Games[a.id].order < Config.Games[b.id].order end)
--@if place=cabinet&framework!=standalone
Page.config = { games = shown, price = Config.Price > 0 and Config.Price or nil }
--@else
Page.config = { games = shown }
--@end

--@if place=cabinet
---@param what string
---@param data table
---@return table answer
function Ask(what, data)
--@else
---@param what string
---@param data table
---@return table answer
local function ask(what, data)
--@end
    last = last + 1
    local id, answer = last, promise.new()
    waiting[id] = answer
    TriggerServerEvent('{{name}}:ask', id, what, data)
    SetTimeout(8000, function()
        if waiting[id] then
            waiting[id] = nil
            answer:resolve({ problem = 'no_answer' })
        end
    end)
    return Citizen.Await(answer)
end

RegisterNetEvent('{{name}}:answer', function(id, value)
    local answer = waiting[id]
    waiting[id] = nil
    if answer then answer:resolve(value) end
end)

for _, what in ipairs({ 'home', 'begin', 'turn', 'finish', 'players', 'challenge' }) do
    RegisterNUICallback(what, function(data, cb)
--@if place=cabinet
        cb(Ask(what, data))
--@else
        cb(ask(what, data))
--@end
    end)
end

RegisterNUICallback('playing', function(data, cb)
    cb({})
    Page.game(data.on == true)
end)

---@param text string
local function tell(text)
    BeginTextCommandThefeedPost('STRING')
    AddTextComponentSubstringPlayerName(text)
    EndTextCommandThefeedPostTicker(false, true)
end

RegisterNetEvent('{{name}}:challenged', function(duel)
    tell(locale('challenged_you', duel.name, locale(duel.game), duel.score))
--@if place=phone
    if App.open then App.send('challenged', duel) end
--@else
    if Page.open then Page.send('challenged', duel) end
--@end
end)

RegisterNetEvent('{{name}}:duel', function(duel)
    tell(locale(duel.score > duel.mine and 'duel_lost_to' or 'duel_won_over', duel.name, duel.score))
--@if place=phone
    if App.open then App.send('duel', duel) end
--@else
    if Page.open then Page.send('duel', duel) end
--@end
end)

-- Shows a puzzle and carries the answer. For a puzzle the server started, the server decides.
local round ---@type { answer: promise, token: integer?, puzzle: table?, tries: integer }? the puzzle on screen

---@param game string
---@param level integer
---@param seed integer
---@param token integer? of a puzzle the server started
---@param code string? without a token: the code to guess
---@return boolean
local function show(game, level, seed, token)
    if round then return false end
    local mine = { answer = promise.new(), token = token, puzzle = not token and Puzzles.make(game, level, seed) or nil, tries = 0 }
    round = mine
    local puzzle = Puzzles.make(game, level, token and game == 'code' and 1 or seed) -- the server keeps its code to itself
    puzzle.code = nil
    local shown = Page.show({ game = game, puzzle = puzzle, seconds = Config.Seconds[game][level] }, function()
        if round == mine then
            round = nil
            mine.answer:resolve(false)
        end
    end)
    if not shown then
        round = nil
        return false
    end
    return Citizen.Await(mine.answer)
end

RegisterNUICallback('done', function(data, cb)
    cb({})
    local mine = round
    if not mine then return end
    round = nil
    Page.hide()
    if mine.token then TriggerServerEvent('{{name}}:done', mine.token, data.answer) end
    mine.answer:resolve(data.answer ~= nil and data.answer ~= false)
end)

local guessed ---@type promise?
RegisterNUICallback('guess', function(data, cb)
    if not round then return cb({}) end
    if round.token then
        guessed = promise.new()
        TriggerServerEvent('{{name}}:guess', round.token, data.guess)
        return cb(Citizen.Await(guessed))
    end
    round.tries = round.tries + 1
    local place, digit = Puzzles.compare(round.puzzle.code, tostring(data.guess))
    cb({ place = place, digit = digit, over = round.tries >= round.puzzle.tries })
end)

RegisterNetEvent('{{name}}:guessed', function(result)
    if guessed then guessed:resolve(result) end
    guessed = nil
end)

RegisterNetEvent('{{name}}:start', function(token, game, level, seed)
    if not show(game, level, seed, token) then TriggerServerEvent('{{name}}:done', token, false) end
end)

---@param game 'timing'|'pins'|'code'|'wires'|'sequence'
---@param options { level: integer? }?
---@return boolean
exports('play', function(game, options)
    if not Config.Seconds[game] then error(('there is no game %s'):format(tostring(game)), 2) end
    local level = math.max(1, math.min(5, options and options.level or Config.Level))
    return show(game, level, math.random(1, 2147483646))
end)

if Config.Demo then
    RegisterCommand('{{ident}}_demo', function(_, args)
        print(exports[GetCurrentResourceName()]:play(args[1] or 'timing', { level = tonumber(args[2]) }) and 'open' or 'still closed')
    end, false)
end

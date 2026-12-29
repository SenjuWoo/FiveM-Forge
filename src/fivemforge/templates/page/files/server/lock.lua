-- Starts a puzzle for a player, draws it again from the same number, and looks at the answers and at the time they took.
-- A program that reads the page can still solve it: give a puzzle a price, a place and a pause, as for everything of value.
---@type table<integer, { token: integer, game: string, puzzle: table, answer: promise, at: integer, till: integer, tries: integer }>
local open = {}
local tokens = 0

---@param src integer
---@param ok boolean
local function finish(src, ok)
    local round = open[src]
    open[src] = nil
    if round then round.answer:resolve(ok) end
end

---Waits for the player. false when the puzzle was not solved, was closed, or another one is open.
---@param src integer
---@param game 'timing'|'pins'|'code'|'wires'|'sequence'
---@param options { level: integer? }?
---@return boolean
exports('start', function(src, game, options)
    if not Config.Seconds[game] then error(('there is no game %s'):format(tostring(game)), 2) end
    if open[src] or not GetPlayerName(src) then return false end

    tokens = tokens + 1
    local level = math.max(1, math.min(5, options and options.level or Config.Level))
    local seed, now = math.random(1, 2147483646), GetGameTimer()
    local round = {
        token = tokens, game = game, puzzle = Puzzles.make(game, level, seed), answer = promise.new(),
        at = now, till = now + Config.Seconds[game][level] * 1000 + 3000, tries = 0,
    }
    open[src] = round
    TriggerClientEvent('{{name}}:start', src, round.token, game, level, game == 'code' and 1 or seed)
    SetTimeout(round.till - now + 2000, function()
        if open[src] == round then finish(src, false) end
    end)
    return Citizen.Await(round.answer)
end)

RegisterNetEvent('{{name}}:done', function(token, answer)
    local src = source
    local round = open[src]
    if not round or round.token ~= token then return end

    local took = GetGameTimer() - round.at
    local right, least = Puzzles.check(round.game, round.puzzle, answer)
    finish(src, right and took >= least and GetGameTimer() <= round.till)
end)

RegisterNetEvent('{{name}}:guess', function(token, guess)
    local src = source
    local round = open[src]
    if not round or round.token ~= token or round.game ~= 'code' or not Guard.allow(src, 'guess', 3, 4) then return end
    if type(guess) ~= 'string' or #guess ~= round.puzzle.length or guess:find('%D') then return end

    round.tries = round.tries + 1
    local place, digit = Puzzles.compare(round.puzzle.code, guess)
    local over = round.tries >= round.puzzle.tries or GetGameTimer() > round.till
    TriggerClientEvent('{{name}}:guessed', src, { place = place, digit = digit, over = over })
    if place == round.puzzle.length then finish(src, not (GetGameTimer() > round.till)) elseif over then finish(src, false) end
end)

AddEventHandler('playerDropped', function()
    finish(source, false)
end)

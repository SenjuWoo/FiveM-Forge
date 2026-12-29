local sim, ann

before_each(function()
    sim = Sim.new()
    ann = sim:join('Ann')
    ann:nui('ready')
end)

---Starts a puzzle from the server. Returns the token, and a function that reads the result later.
local function start(game, level)
    sim:eval('{{name}}', "local src, game, options = ... Result = nil CreateThread(function() Result = { exports['{{name}}']:start(src, game, options) } end)", ann.id, game, { level = level })
    sim:advance(200)
    local token, name, hard, seed = ann:last('{{name}}:start')
    return token, function() return (sim:eval('{{name}}', 'return Result') or {})[1] end, name, hard, seed
end

---What a player who solves it would send.
local function solve(game, level, seed)
    return sim:eval('{{name}}', [[
        local game, level, seed = ...
        local puzzle = Puzzles.make(game, level, seed)
        if game == 'timing' then
            local times = {}
            for i, from in ipairs(puzzle.rounds) do times[i] = (from + puzzle.width / 2) / puzzle.speed * 1000 end
            return times
        end
        return puzzle.pins or puzzle.order or puzzle.steps
    ]], game, level, seed)
end

describe('a puzzle of the server', function()
    for _, game in ipairs({ 'timing', 'pins', 'wires', 'sequence' }) do
        it('opens for the right answer: ' .. game, function()
            local token, result, _, level, seed = start(game, 3)
            sim:advance(6000)
            ann:emit('{{name}}:done', token, solve(game, level, seed))
            sim:advance(200)
            expect(result()):is(true)
        end)

        it('stays shut for a wrong or impossible one: ' .. game, function()
            for _, answer in ipairs({ {}, { 1, 2, 3 }, { 0 / 0, 0 / 0, 0 / 0, 0 / 0, 0 / 0, 0 / 0 }, true, 'open' }) do
                local token, result = start(game, 3)
                sim:advance(6000)
                ann:emit('{{name}}:done', token, answer)
                sim:advance(200)
                expect(result()):is(false)
            end
        end)

        it('believes nobody who solves it at once: ' .. game, function()
            local token, result, _, level, seed = start(game, 3)
            ann:emit('{{name}}:done', token, solve(game, level, seed))
            sim:advance(200)
            expect(result()):is(false)
        end)
    end

    it('never tells the code, only how close a guess was', function()
        local token, result, _, _, seed = start('code', 2)
        expect(seed):is(1)
        ann:emit('{{name}}:guess', token, '0123')
        sim:advance(1000)
        expect(ann:last('{{name}}:guessed')):has({ over = false })
        for i = 1, 20 do
            ann:emit('{{name}}:guess', token, ('%04d'):format(i))
            sim:advance(400)
        end
        expect(result()):is(false)
    end)

    it('ends by itself, by closing and when the player leaves', function()
        local _, result = start('pins', 5)
        ann:nui('close')
        sim:advance(200)
        expect(result()):is(false)

        _, result = start('pins', 5)
        sim:advance(50000)
        expect(result()):is(false)

        _, result = start('pins', 5)
        ann:drop('left')
        sim:advance(200)
        expect(result()):is(false)
    end)
end)

describe('a puzzle of the client', function()
    it('needs no server', function()
        ann:eval('{{name}}', "CreateThread(function() Won = exports['{{name}}']:play('sequence', { level = 1 }) end)")
        sim:advance(100)
        local puzzle = ann:nuiMessages('open')[1].data.puzzle
        expect(puzzle.steps):count(4)
        ann:nui('done', { answer = puzzle.steps })
        sim:advance(100)
        expect(ann:eval('{{name}}', 'return Won')):is(true)
        expect(ann:nuiFocus()):is(false)
    end)
end)

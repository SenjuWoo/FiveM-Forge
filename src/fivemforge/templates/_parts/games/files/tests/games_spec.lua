local sim, ann, bob
--@if game=all
local GAME = 'snake'
--@else
local GAME = '{{game}}'
--@end

---Asks the server the way the page does, or a modified client.
---@param player table
---@param what string
---@param data table?
local function ask(player, what, data)
    player:emit('{{name}}:ask', 1, what, data)
    sim:advance(300)
    local _, answer = player:last('{{name}}:answer')
    return answer
end

---@param player table
---@param game string?
---@param duel integer?
local function begin(player, game, duel)
--@if place=cabinet
    if player == bob then ann:emit('{{name}}:left') end -- one machine, one player
    ask(player, 'sit', { machine = 1 })
--@end
    return ask(player, 'begin', { game = game or GAME, duel = duel })
end

--@if place=cabinet
local SEAT = "\nConfig.Cabinets = { { coords = vector4(0.0, 0.0, 30.0, 0.0), machine = 'classic', game = '%s' }, { coords = vector4(900.0, 0.0, 30.0, 0.0), machine = 'two', game = '%s' } }"

--@end
---@param game string?
local function start(game)
--@if place=cabinet
    sim = Sim.new{ files = { ['{{name}}/config/cabinets.lua'] = function(old) return old .. SEAT:format(game or GAME, game or GAME) end } }
--@else
    sim = Sim.new()
--@end
    ann, bob = sim:join('Ann'), sim:join('Bob')
    for _, player in ipairs({ ann, bob }) do
--@if framework!=standalone
        player:login():setMoney('cash', 100)
--@end
        player:setCoords(0.0, -1.0, 31.0)
        player:nui('ready')
    end
    sim:advance(1000)
end

before_each(function() start() end)

--@if game!=cards,quiz
describe('a round', function()
    it('counts the points the time allows, and keeps the best', function()
        local round = begin(ann)
        sim:advance(20000)
        local done = ask(ann, 'finish', { round = round.round, score = 40 })
        expect(done):has({ score = 40, record = true, best = 40, rank = 1 })

        round = begin(ann)
        sim:advance(20000)
        done = ask(ann, 'finish', { round = round.round, score = 30 })
        expect(done):has({ score = 30, record = false, best = 40 })
        expect(ask(bob, 'home', { game = GAME }).board[1]):has({ score = 40, me = false })
        expect(sim:export('{{name}}', 'board', GAME)):count(1)
    end)

    it('does not count what nobody can reach', function()
        for _, score in ipairs({ 1000000, -5, 1.5, 0 / 0, 'much' }) do
            local round = begin(ann)
            expect(ask(ann, 'finish', { round = round.round, score = score }).problem):is('not_counted')
        end
        expect(sim:export('{{name}}', 'board', GAME)):count(0)
    end)

    it('counts once', function()
        local round = begin(ann)
        sim:advance(5000)
        ask(ann, 'finish', { round = round.round, score = 20 })
        expect(ask(ann, 'finish', { round = round.round, score = 40 }).problem):is('no_round')
    end)
end)

describe('a duel', function()
    it('gives the other player the same round, once', function()
        local round = begin(ann)
        sim:advance(9000)
        ask(ann, 'finish', { round = round.round, score = 30 })
        expect(ask(ann, 'challenge', { target = bob.id })):has({ ok = true })
        expect(ask(ann, 'challenge', { target = bob.id }).problem):is('duel_open')
        expect(bob:last('{{name}}:challenged')):has({ score = 30 })

        local duel = ask(bob, 'home', { game = GAME }).duels[1]
        local again = begin(bob, nil, duel.id)
        expect(again.seed):is(round.seed)
        expect(begin(ann, nil, duel.id).problem):is('duel_gone')
        sim:advance(9000)
        expect(ask(bob, 'finish', { round = again.round, score = 35 }).duel.score):is(30)
        expect(ann:last('{{name}}:duel')):has({ score = 35, mine = 30 })
        expect(ask(bob, 'home', { game = GAME }).duels):count(0)
    end)

    it('is lost when the other one walks away', function()
        local round = begin(ann)
        ask(ann, 'finish', { round = round.round, score = 10 })
        ask(ann, 'challenge', { target = bob.id })
        begin(bob, nil, ask(bob, 'home', { game = GAME }).duels[1].id)
        bob:drop()
        sim:advance(300)
        expect(ann:last('{{name}}:duel')):has({ score = 0, mine = 10 })
    end)

    it('needs a finished round and somebody else', function()
        expect(ask(ann, 'challenge', { target = bob.id }).problem):is('nobody')
        ask(ann, 'finish', { round = begin(ann).round, score = 10 })
        for _, target in ipairs({ ann.id, 999, 'bob', -1 }) do expect(ask(ann, 'challenge', { target = target }).problem):is('nobody') end
    end)
end)

--@end
--@if game=cards,all
describe('the cards', function()
    before_each(function() start('cards') end)

    it('are dealt by the server, and the second card of the house stays hidden', function()
        local round = begin(ann, 'cards')
        expect(round.seed):is(0)
        expect(round.first):has({ phase = 'bet', chips = 100 })
        local view = ask(ann, 'turn', { round = round.round, move = { bet = 10 } })
        for _ = 1, 30 do -- a first hand of 21 is paid at once: go on until one is open
            if view.phase == 'play' then break end
            ask(ann, 'turn', { round = round.round, move = { act = 'next' } })
            view = ask(ann, 'turn', { round = round.round, move = { bet = 10 } })
        end
        expect(view.player):count(2)
        expect(view.house):count(1)
        expect(view.houseWorth):is(nil)
        view = ask(ann, 'turn', { round = round.round, move = { act = 'stand' } })
        expect(view.houseWorth >= 17):is(true)
    end)

    it('refuse bets and moves that do not exist', function()
        local round = begin(ann, 'cards')
        for _, move in ipairs({ { bet = 7 }, { bet = -10 }, { bet = 1000 }, { act = 'hit' }, { act = 'win' }, 'bet' }) do
            expect(ask(ann, 'turn', { round = round.round, move = move }).problem):is('not_now')
        end
        expect(ask(ann, 'finish', { round = round.round, score = 99999 }).score):is(100)
    end)
end)

--@end
--@if game=quiz,all
describe('the quiz', function()
    before_each(function() start('quiz') end)

    it('says what was right only after the answer', function()
        local round = begin(ann, 'quiz')
        expect(round.first.right):is(nil)
        local said = ask(ann, 'turn', { round = round.round, move = { answer = 1 } })
        expect(said.gained > 0):is(said.right == 1)
        expect(ask(ann, 'turn', { round = round.round, move = { answer = said.right } }).problem):is('not_now')
        local second = ask(ann, 'turn', { round = round.round, move = { act = 'next' } })
        expect(second.number):is(2)
    end)

    it('gives nothing for a late answer, and ends after the last question', function()
        local round = begin(ann, 'quiz')
        for number = 1, round.first.of do
            sim:advance(20000)
            expect(ask(ann, 'turn', { round = round.round, move = { answer = 1 } })):has({ gained = 0, last = number == round.first.of })
            ask(ann, 'turn', { round = round.round, move = { act = 'next' } })
        end
        expect(ask(ann, 'finish', { round = round.round, score = 5000 }).score):is(0)
    end)
end)

--@end
describe('a modified client', function()
    it('starts nothing that does not exist', function()
        expect(begin(ann, 'chess').problem):exists()
        expect(ask(ann, 'turn', { round = 1, move = {} }).problem):is('no_round')
        ann:emit('{{name}}:ask', 'x', 'begin', {})
        ann:emit('{{name}}:ask', 1, 'nameOf', {})
        ann:emit('{{name}}:ask', 1, 'home', 'text')
        sim:advance(300)
    end)
end)

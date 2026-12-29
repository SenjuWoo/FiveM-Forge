local sim, ann, bob

---@param player table
---@param what string
---@param data table?
local function ask(player, what, data)
    player:emit('{{name}}:ask', 1, what, data)
    sim:advance(400)
    local _, answer = player:last('{{name}}:answer')
    return answer
end

before_each(function()
    sim = Sim.new()
    ann, bob = sim:join('Ann'), sim:join('Bob')
    for _, player in ipairs({ ann, bob }) do
--@if framework!=standalone
        player:login():setMoney('bank', 1000)
--@end
        player:nui('ready')
    end
    sim:advance(500)
end)


describe('a room', function()
    it('shows everybody what somebody writes, under the chosen name', function()
        expect(ask(ann, 'rename', { name = 'Night Owl' }).name):is('Night Owl')
        expect(ask(ann, 'write', { room = 'city', text = '  Hello   there  ' }).id):is(1)
        local action, data = bob:last('{{name}}:push')
        expect(action):is('message')
        expect(data.message):has({ name = 'Night Owl', text = 'Hello   there' })
        expect(data.message.by):is(nil)
        expect(ask(ann, 'read', { room = 'city' }).messages[1].mine):is(true)
        expect(ask(bob, 'read', { room = 'city' }).messages[1].mine):is(nil)
    end)

    it('keeps the messages after a restart', function()
        ask(ann, 'write', { room = 'city', text = 'Still here?' })
        sim:restart('{{name}}')
        expect(ask(bob, 'read', { room = 'city' }).messages):count(1)
    end)

    it('refuses what is no message, and a flood', function()
        for _, text in ipairs({ '', '   ', ('x'):rep(300), 5, {} }) do expect(ask(ann, 'write', { room = 'city', text = text }).problem):is('not_sent') end
        expect(ask(ann, 'write', { room = 'cellar', text = 'Hi' }).problem):is('not_sent')
        local slow
        for _ = 1, 8 do slow = ask(ann, 'write', { room = 'city', text = 'Again' }).problem end
        expect(slow):is('slow_down')
    end)
end)

describe('a message', function()
    it('is taken back by who wrote it, or by a moderator', function()
        ask(ann, 'write', { room = 'city', text = 'Oops' })
        expect(ask(bob, 'delete', { room = 'city', id = 1 }).problem):is('not_now')
        bob:allow('{{name}}.moderate')
        expect(ask(bob, 'delete', { room = 'city', id = 1 })):has({ ok = true })
        expect(ask(ann, 'read', { room = 'city' }).messages):count(0)
    end)
end)

describe('a name', function()
    it('belongs to one player', function()
        ask(ann, 'rename', { name = 'Boss' })
        expect(ask(bob, 'rename', { name = 'boss' }).problem):is('name_taken')
        expect(ask(bob, 'rename', { name = '' }).problem):is('bad_name')
    end)
end)

describe('a modified client', function()
    it('asks for nothing that does not exist', function()
        for _, what in ipairs({ 'id', 'load', 5, {} }) do ann:emit('{{name}}:ask', 1, what, {}) end
        ann:emit('{{name}}:ask', 'x', 'start')
        sim:advance(300)
        expect(ann:last('{{name}}:answer')):is(nil)
    end)
end)

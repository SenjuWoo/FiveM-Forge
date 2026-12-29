local sim, ann, bob

local SEAT = "\nConfig.Cabinets = { { coords = vector4(0.0, 0.0, 30.0, 0.0), machine = 'classic', game = Config.First } }"

before_each(function()
    sim = Sim.new{ files = { ['{{name}}/config/cabinets.lua'] = function(old) return old .. SEAT end } }
    ann, bob = sim:join('Ann'), sim:join('Bob')
    for _, player in ipairs({ ann, bob }) do
--@if framework!=standalone
        player:login():setMoney('cash', 100)
--@end
        player:setCoords(0.0, -1.0, 31.0)
        player:nui('ready')
    end
    sim:advance(1500)
end)

---@param player table
---@param what string
---@param data table?
local function ask(player, what, data)
    player:emit('{{name}}:ask', 1, what, data)
    sim:advance(300)
    local _, answer = player:last('{{name}}:answer')
    return answer
end

describe('a machine', function()
    it('is played by one player at a time', function()
        ann:press(38)
        sim:advance(1500)
        expect(ann:nuiFocus()):is(true)
        expect(select(2, bob:last('{{name}}:taken'))):exists()
        expect(ask(bob, 'sit', { machine = 1 }).problem):is('taken')

        ann:nui('close')
        sim:advance(500)
        expect(ann:nuiFocus()):is(false)
        expect(ask(bob, 'sit', { machine = 1 })):has({ ok = true })
    end)

    it('is free again when the player leaves the server', function()
        ask(ann, 'sit', { machine = 1 })
        ann:drop()
        sim:advance(300)
        expect(ask(bob, 'sit', { machine = 1 })):has({ ok = true })
    end)

    it('has to be near', function()
        ann:setCoords(50.0, 0.0, 31.0)
        expect(ask(ann, 'sit', { machine = 1 }).problem):is('too_far')
        expect(ask(ann, 'begin', { game = 'snake' }).problem):exists()
        expect(ask(ann, 'sit', { machine = 99 }).problem):is('too_far')
    end)
--@if framework!=standalone

    it('takes the price, and nothing from who cannot pay', function()
        local game = ann:last('{{name}}:machines')[1].game
        ask(ann, 'sit', { machine = 1 })
        expect(ask(ann, 'begin', { game = game }).round):exists()
        expect(ann:money('cash')):is(95)
        ann:setMoney('cash', 0)
        expect(ask(ann, 'begin', { game = game }).problem):is('no_money')
    end)
--@end
end)

describe('an admin', function()
    it('places a machine where they stand, and it is still there after a restart', function()
        ann:allow('command.{{ident}}_place'):allow('command.{{ident}}_remove')
        ann:setCoords(200.0, 200.0, 31.0)
        ann:command('{{ident}}_place')
        sim:advance(300)
        expect(ann:last('{{name}}:machines')):count(2)
        sim:restart('{{name}}')
        ann:nui('ready')
        sim:advance(1500)
        expect(ann:last('{{name}}:machines')):count(2)
        ann:command('{{ident}}_remove')
        sim:advance(300)
        expect(ann:last('{{name}}:machines')):count(1)
    end)

    it('has to be one', function()
        bob:command('{{ident}}_place')
        sim:advance(300)
        expect(bob:last('{{name}}:machines')):count(1)
    end)
end)

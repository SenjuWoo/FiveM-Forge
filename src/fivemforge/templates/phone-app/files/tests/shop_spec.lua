local sim, ann, bob, config, first, second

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
    config = sim:eval('{{name}}', 'return Config')
    first, second = config.Goods[1], config.Goods[2]
end)


describe('an order', function()
    it('is paid at once and taken when it has arrived', function()
        local before = ask(ann, 'start').balance
        local answer = ask(ann, 'buy', { lines = { { item = first.item, count = 2 }, { item = second.item, count = 1 } } })
        local total = first.price * 2 + second.price + config.Fee
        expect(answer.balance):is(before - total)
        expect(answer.orders[1]):has({ total = total })

        local id = answer.orders[1].id
        expect(ask(ann, 'take', { id = id }).problem):is('not_there_yet')
        sim:advance((config.Seconds + 1) * 1000)
        expect((ann:last('{{name}}:push'))):is('ready')
        expect(ask(ann, 'take', { id = id }).orders):count(0)
        expect(ask(ann, 'take', { id = id }).problem):is('not_now')
--@if framework!=standalone
        expect(ann:items(first.item)):is(2)
--@end
    end)

    it('belongs to one player', function()
        local id = ask(ann, 'buy', { lines = { { item = first.item, count = 1 } } }).orders[1].id
        sim:advance((config.Seconds + 1) * 1000)
        expect(ask(bob, 'take', { id = id }).problem):is('not_now')
    end)

    it('is refused without money, and when too many are open', function()
        local dear = config.Goods[1]
        for _, good in ipairs(config.Goods) do if good.price > dear.price then dear = good end end
        expect(ask(ann, 'buy', { lines = { { item = dear.item, count = config.Most } } }).problem):is('no_money')
        for _ = 1, config.Open do ask(ann, 'buy', { lines = { { item = first.item, count = 1 } } }) end
        expect(ask(ann, 'buy', { lines = { { item = first.item, count = 1 } } }).problem):is('too_many')
    end)
end)

describe('a modified basket', function()
    it('costs nothing and gives nothing', function()
        local before = ask(ann, 'start').balance
        for _, line in ipairs({ { item = first.item, count = -1 }, { item = first.item, count = 0.5 }, { item = first.item, count = 1000 }, { item = 'weapon_rpg', count = 1 }, { count = 1 }, 'all' }) do
            expect(ask(ann, 'buy', { lines = { line } }).problem):is('not_now')
        end
        expect(ask(ann, 'buy', { lines = { { item = first.item, count = 1 }, { item = first.item, count = 1 } } }).problem):is('not_now')
        expect(ask(ann, 'start')):has({ balance = before, orders = {} })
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

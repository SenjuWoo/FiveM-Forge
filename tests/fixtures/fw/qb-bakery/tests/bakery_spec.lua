-- Says nothing about a framework: it passes on QBCore before the port and on the target after it.
local NAME = 'qb-bakery'

-- how many messages with this text reached the player's screen
local function told(p, text)
    local n = 0
    for _, message in ipairs(p:nuiMessages()) do
        if json.encode(message):find(text, 1, true) then n = n + 1 end
    end
    return n
end

describe('bakery', function()
    local sim, anna

    before_each(function()
        sim = Sim.new { items = { 'flour', 'bread', 'lemonade' } }
        anna = sim:join { name = 'Anna' }
        anna:login()
        anna:setCoords(vec3(0.0, 0.0, 70.0))
        anna:setMoney('cash', 100)
        anna:setMoney('bank', 0)
    end)

    it('sells flour for cash', function()
        anna:emit(NAME .. ':server:buyFlour', 2)
        sim:advance(100)
        expect(anna:money('cash')):equals(60)
        expect(anna:items('flour')):equals(2)
        expect(told(anna, 'bought flour')):equals(1)
    end)

    it('does not sell on credit or for a made up amount', function()
        anna:emit(NAME .. ':server:buyFlour', 9)
        anna:emit(NAME .. ':server:buyFlour', -3)
        anna:emit(NAME .. ':server:buyFlour', 'many')
        sim:advance(100)
        expect(anna:money('cash')):equals(100)
        expect(anna:items('flour')):equals(0)
        expect(told(anna, 'cannot pay')):equals(1)
    end)

    it('bakes bread out of flour and counts it', function()
        anna:give('flour', 2)
        anna:command('bake')
        sim:advance(500)
        anna:command('bake')
        sim:advance(500)
        expect(anna:items('bread')):equals(2)
        expect(anna:items('flour')):equals(0)
        expect(told(anna, 'number 2')):equals(1)
        anna:command('bake')
        sim:advance(500)
        expect(told(anna, 'no flour')):equals(1)
    end)

    it('pays the bank for bread, twice for a police officer of grade 1', function()
        anna:give('bread', 2)
        anna:emit(NAME .. ':server:sell')
        sim:advance(200)
        expect(anna:money('bank')):equals(45)
        anna:setJob('police', 1)
        anna:emit(NAME .. ':server:sell')
        sim:advance(200)
        expect(anna:money('bank')):equals(135)
        expect(anna:items('bread')):equals(0)
        anna:emit(NAME .. ':server:sell')
        sim:advance(200)
        expect(told(anna, 'No bread')):equals(1)
        expect(sim:sql('SELECT price FROM bakery_sales')):count(2)
    end)

    it('knows the job and the number of sales on the client', function()
        anna:give('bread', 1)
        anna:emit(NAME .. ':server:sell')
        anna:setJob('police', 0)
        sim:advance(200)
        anna:command('baker')
        sim:advance(500)
        expect(told(anna, 'police, 1 sold, open')):equals(1)
    end)

    it('drinks water that is used', function()
        anna:give('lemonade', 1)
        anna:use('lemonade')
        sim:advance(500)
        expect(anna:items('lemonade')):equals(0)
        expect(told(anna, 'Refreshing')):equals(1)
    end)
end)

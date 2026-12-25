-- Says nothing about a framework: it passes on ESX before the port and on the target after it.
local function told(p, text)
    local n = 0
    for _, message in ipairs(p:nuiMessages()) do
        if json.encode(message):find(text, 1, true) then n = n + 1 end
    end
    return n
end

describe('fishing', function()
    local sim, tom

    before_each(function()
        sim = Sim.new { items = { 'fish', 'bait' } }
        tom = sim:join { name = 'Tom' }
        tom:login()
        tom:setCoords(vec3(1300.0, 4200.0, 30.0))
        tom:setMoney('cash', 100)
        tom:setMoney('bank', 0)
        sim:advance(1000)
    end)

    it('greets a player who loads', function()
        expect(told(tom, 'you have 0 fish')):equals(1)
        expect(told(tom, 'Cast with')):equals(1)
    end)

    it('sells bait only to who can pay', function()
        tom:emit('esx_fishing:buyBait', 4)
        sim:advance(200)
        expect(tom:items('bait')):equals(4)
        expect(tom:money('cash')):equals(80)
        tom:emit('esx_fishing:buyBait', 50)
        tom:emit('esx_fishing:buyBait', -5)
        sim:advance(200)
        expect(tom:items('bait')):equals(4)
        expect(told(tom, 'cannot pay')):equals(1)
    end)

    it('catches a fish for bait, not faster than allowed', function()
        tom:give('bait', 2)
        tom:command('fish')
        sim:advance(500)
        tom:command('fish')
        sim:advance(500)
        expect(tom:items('fish')):equals(1)
        expect(tom:items('bait')):equals(1)
        expect(told(tom, 'do not bite')):equals(1)
        sim:advance(5000)
        tom:command('fish')
        sim:advance(500)
        expect(tom:items('fish')):equals(2)
        sim:advance(5000)
        tom:command('fish')
        sim:advance(500)
        expect(told(tom, 'You need bait')):equals(1)
    end)

    it('pays half more to a police officer above the lowest grade', function()
        tom:give('fish', 3)
        tom:emit('esx_fishing:sell')
        sim:advance(200)
        expect(tom:money('cash')):equals(130)
        tom:setJob('police', 1)
        sim:advance(200)
        expect(told(tom, 'sells for more')):above(0)
        tom:give('fish', 1)
        tom:emit('esx_fishing:sell')
        sim:advance(200)
        expect(tom:money('cash')):equals(145)
        tom:emit('esx_fishing:sell')
        sim:advance(200)
        expect(told(tom, 'Nothing to sell')):equals(1)
    end)

    it('shows job and cash of the client', function()
        tom:setJob('police', 1)
        sim:advance(200)
        tom:command('fishprice')
        sim:advance(200)
        expect(told(tom, 'of grade 1 has $100')):equals(1)
    end)

    it('lets only the boss pay the crew', function()
        local ann = sim:join { name = 'Ann' }
        ann:login()
        ann:setMoney('bank', 0)
        tom:setJob('police', 1)
        ann:setJob('police', 4)
        tom:emit('esx_fishing:payday')
        sim:advance(200)
        expect(tom:money('bank')):equals(0)
        ann:emit('esx_fishing:payday')
        sim:advance(200)
        expect(tom:money('bank')):equals(250)
        expect(ann:money('bank')):equals(250)
    end)
end)

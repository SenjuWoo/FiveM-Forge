describe('the framework layer', function()
    local sim, p, usable

    local function ask(name, ...) return sim:eval('{{name}}', ('return Framework.%s(...)'):format(name), ...) end

    before_each(function()
        local core = Sim.new():framework()
        usable = (core == 'ox' or core == 'own') and "server = { export = '{{name}}.use' }" or nil -- there the inventory finds the script by this line
        sim = Sim.new({ items = { 'iron', { name = 'whistle', ox = usable } }, jobs = { smith = { 'Helper', 'Smith' } } })
        p = sim:join('Ann'):login({ first = 'Ann', last = 'Lee', cash = 100, bank = 50 })
    end)

    it('knows who somebody is', function()
        expect(ask('charId', p.id)):type('string')
        expect(ask('charName', p.id)):is('Ann Lee')
        expect(ask('charId', 99)):is(nil)
    end)

    it('takes all of the money or none', function()
        expect(ask('removeMoney', p.id, 'cash', 101, 'test')):is(false)
        expect(ask('getMoney', p.id, 'cash')):is(100)
        expect(ask('removeMoney', p.id, 'cash', 60, 'test')):is(true)
        expect(ask('addMoney', p.id, 'bank', 10, 'test')):is(true)
        expect(p:money('cash')):is(40)
        expect(p:money('bank')):is(60)
    end)

    it('takes all of the items or none, and gives them back', function()
        expect(ask('itemKnown', 'iron')):is(true)
        expect(ask('itemKnown', 'no_such_item')):is(false)
        expect(ask('addItem', p.id, 'iron', 3)):is(true)
        expect(ask('removeItem', p.id, 'iron', 4)):is(false)
        expect(ask('removeItem', p.id, 'iron', 2)):is(true)
        ask('returnItem', p.id, 'iron', 2)
        expect(ask('itemCount', p.id, 'iron')):is(3)
    end)

    it('follows the job', function()
        sim:eval('{{name}}', 'Seen = {} Framework.onJobChange(function(_, job) Seen[#Seen + 1] = job and job.name or "none" end)')
        local first = (sim:framework() == 'ox' or sim:framework() == 'own') and 1 or 0
        p:setJob('smith', first + 1, true)
        sim:advance(500)
        expect(ask('job', p.id)):has({ name = 'smith', grade = first + 1, gradeLabel = 'Smith', duty = true, boss = true })
        expect(ask('onDuty', 'smith')):is(1)
        ask('setDuty', p.id, false)
        sim:advance(500)
        expect(ask('job', p.id).duty):is(false)
        expect(sim:eval('{{name}}', 'return Seen[#Seen]')):is('smith')
    end)

    it('hears when an item is used', function()
        sim:eval('{{name}}', "Used = {} Framework.onUse('whistle', function(src) Used[#Used + 1] = src end)")
        p:give('whistle', 1):use('whistle')
        expect(sim:eval('{{name}}', 'return Used')):equals({ p.id })
        expect(ask('hasItem', p.id, 'whistle')):is(true)
    end)
--@if uses_staff=yes

    it('sets the job of somebody who is away', function()
        local id = ask('charId', p.id)
        local grades = ask('grades', 'smith')
        expect(#grades):is(2)
        p:drop('quit')
        sim:advance(1000)
        expect(ask('setJob', id, 'smith', grades[1].grade)):is(true)
        expect(ask('staff', 'smith')):equals({ { id = id, name = 'Ann Lee', grade = grades[1].grade } })
        expect(ask('setJob', id, 'smith')):is(true)
        expect(ask('staff', 'smith')):count(0)
    end)
--@end
end)

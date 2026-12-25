-- Runs on each framework: the helpers drive the genuine code.
local FRAMEWORK <const> = Sim.new():framework()

if FRAMEWORK then
    local sim, ann
    local low = (FRAMEWORK == 'ox' or FRAMEWORK == 'nd') and 1 or 0 -- where grades start

    before_each(function()
        sim = Sim.new{ items = { 'relic' }, jobs = { smith = { 'Recruit', 'Boss' } } }
        ann = sim:join('Ann'):login({ job = 'smith', grade = low + 1, duty = true, cash = 500, bank = 70, items = { relic = 2 } })
    end)

    it('gives a character job, money and items', function()
        expect(ann:character()):exists()
        local job = ann:job()
        expect(job.name):is('smith')
        expect(job.boss):is(true)
        expect(ann:money('cash')):is(500)
        expect(ann:money('bank')):is(70)
        expect(ann:items('relic')):is(2)
    end)

    it('changes them', function()
        ann:setMoney('cash', 20):setJob('smith', low)
        ann:give('relic', 1)
        sim:advance(200)
        expect(ann:money('cash')):is(20)
        expect(ann:job().boss):is(false)
        expect(ann:items('relic')):is(3)
    end)

    it('goes back to the selection', function()
        ann:logout()
        sim:advance(500)
        expect(ann:character()):is(nil)
    end)
end

--[[
    The same tests on every framework:
        fivemforge test . --framework esx     (qbcore, qbox, ox, nd; without --framework there is none)
]]
local FIRST_GRADE = { ox = 1, nd = 1 }

describe('{{name}}', function()
    local sim, p, framework, events
    local function call(name, ...) return sim:export('{{name}}', name, ...) end

    before_each(function()
        sim = Sim.new{ jobs = { quarry = { 'Digger', 'Foreman' } }, items = { { name = 'iron', weight = 1 } } }
        framework = sim:framework()
        events = {}
        for _, name in ipairs({ 'loaded', 'unloaded', 'job' }) do
            sim:eval('{{name}}', [[
                local name = ...
                Seen = Seen or {}
                AddEventHandler('{{name}}:' .. name, function(...) Seen[#Seen + 1] = { name, ... } end)
            ]], name)
        end
        p = sim:join('Ann'):login{ first = 'Ann', last = 'Lee' }
        sim:advance(500)
        events = function(name)
            local n = 0
            for _, e in ipairs(sim:eval('{{name}}', 'Seen')) do if e[1] == name then n = n + 1 end end
            return n
        end
    end)

    it('finds the framework that runs', function()
        local names = { esx = 'esx', qbcore = 'qb', qbox = 'qbx', ox = 'ox', nd = 'nd' }
        expect(call('getFramework')):is(names[framework] or 'standalone')
    end)

    it('reports one load, one unload and the same id everywhere', function()
        expect(call('charId', p.id)):type('string')
        expect(call('isLoaded', p.id)):is(true)
        expect(events('loaded')):is(1)
        expect((p:last('{{name}}:client:loaded'))):is(call('charId', p.id))
        if framework then
            expect(call('getName', p.id)):is('Ann Lee')
            p:logout()
            expect(call('isLoaded', p.id)):is(false)
            expect(call('charId', p.id)):is(nil)
            expect(events('unloaded')):is(1)
        end
        p:drop('quit')
        sim:advance(1000)
        expect(events('unloaded')):is(1)
        expect(events('loaded')):is(1)
    end)

    it('knows the players again after a restart', function()
        sim:restart('{{name}}')
        sim:advance(500)
        expect(call('isLoaded', p.id)):is(true)
        expect(#p:received('{{name}}:client:loaded')):is(2)
    end)

    it('answers for a player who is not there', function()
        expect(call('charId', 999)):is(nil)
        expect(call('getName', 999)):is(nil)
--@if money=yes
        expect(call('getMoney', 999, 'cash')):is(0)
        expect(call('addMoney', 999, 'cash', 5, 'test')):is(false)
        expect(call('removeMoney', 999, 'bank', 5, 'test')):is(false)
--@end
--@if items=yes
        expect(call('itemCount', 999, 'iron')):is(0)
        expect(call('addItem', 999, 'iron', 1)):is(false)
        expect(call('removeItem', 999, 'iron', 1)):is(false)
--@end
--@if job=yes
        expect(call('getJob', 999)):is(nil)
        expect(call('setJob', 999, 'quarry', 1)):is(false)
--@end
--@if licences=yes
        expect(call('hasLicence', 999, 'weapon')):is(false)
        expect(call('giveLicence', 999, 'weapon')):is(false)
--@end
--@if vehicles=yes
        expect(call('vehicles', 999)):count(0)
        expect(call('giveVehicle', 999, 'sultan')):is(false)
--@end
    end)
--@if money=yes

    it('moves money and never below zero', function()
        if not framework then return end
        for _, account in ipairs({ 'cash', 'bank' }) do
            p:setMoney(account, 500)
            expect(call('getMoney', p.id, account)):is(500)
            expect(call('addMoney', p.id, account, 100, 'test')):is(true)
            expect(call('removeMoney', p.id, account, 601, 'test')):is(false)
            expect(call('removeMoney', p.id, account, 600, 'test')):is(true)
            expect(p:money(account)):is(0)
        end
    end)

    it('refuses amounts that are not whole and positive', function()
        if not framework then return end
        p:setMoney('bank', 500)
        for _, amount in ipairs({ -5, 0, 1.5, 0 / 0, 1 / 0, '10', 2 ^ 40 }) do
            expect(call('addMoney', p.id, 'bank', amount, 'test')):is(false)
            expect(call('removeMoney', p.id, 'bank', amount, 'test')):is(false)
        end
        expect(p:money('bank')):is(500)
        call('getMoney', p.id, 'crypto')
        expect(sim:errors("account must be 'cash' or 'bank'")):count(1)
    end)
--@end
--@if items=yes

    it('gives and takes items as a whole', function()
        if not framework then return end
        expect(call('addItem', p.id, 'iron', 3)):is(true)
        expect(call('itemCount', p.id, 'iron')):is(3)
        expect(call('removeItem', p.id, 'iron', 4)):is(false)
        expect(call('itemCount', p.id, 'iron')):is(3)
        expect(call('removeItem', p.id, 'iron', 3)):is(true)
        expect(p:items('iron')):is(0)
        expect(call('canCarry', p.id, 'iron', 2000000)):is(false)
        expect(call('addItem', p.id, 'iron', 2000000)):is(false)
        expect(call('addItem', p.id, 'iron', -1)):is(false)
    end)

    it('runs the function of a usable item', function()
        if not framework then return end
        sim:eval('{{name}}', [[Bridge.onUse('iron', function(src, slot) Used = { src, slot } end)]])
        call('addItem', p.id, 'iron', 2)
        p:use('iron')
        expect(sim:eval('{{name}}', 'Used[1]')):is(p.id)
        expect(call('itemCount', p.id, 'iron')):is(2)
    end)

    it('takes from several stacks', function()
        if not framework or not sim:framework():find('qb') then return end
        call('addItem', p.id, 'iron', 2, { mark = 'a' })
        call('addItem', p.id, 'iron', 2, { mark = 'b' })
        expect(call('itemCount', p.id, 'iron')):is(4)
        expect(call('removeItem', p.id, 'iron', 3)):is(true)
        expect(p:items('iron')):is(1)
    end)
--@end
--@if job=yes

    it('reads, sets and announces the job', function()
        if not framework then return end
        local first = FIRST_GRADE[framework] or 0
        expect(call('setJob', p.id, 'quarry', first + 1)):is(true)
        call('setDuty', p.id, true)
        sim:advance(200)

        local job = call('getJob', p.id)
        expect(job):has({ name = 'quarry', label = 'Quarry', grade = first + 1, gradeLabel = 'Foreman', duty = true, boss = true })
        expect(p:last('{{name}}:client:job')):has({ name = 'quarry' })
        local announced = events('job')
        expect(announced):above(0)
        call('setJob', p.id, 'quarry', first + 1)
        sim:advance(200)
        expect(events('job')):is(announced)
        expect(call('countOnDuty', 'quarry')):is(1)

        expect(call('setJob', p.id, 'nothing', first)):is(false)
        expect(call('setJob', p.id, 'quarry', 44)):is(false)
        expect(call('getJob', p.id).name):is('quarry')
        if framework ~= 'nd' then
            call('setDuty', p.id, false)
            sim:advance(200)
            expect(call('countOnDuty', 'quarry')):is(0)
        end
    end)

    it('announces a job that somebody else took away', function()
        local lose = {
            nd = [[exports.ND_Core:getPlayer(...).removeGroup('quarry')]],
            ox = [[exports.ox_core:CallPlayer(..., 'setGroup', 'quarry', 0)]],
        }
        if not lose[framework] then return end -- the others always have a job
        call('setJob', p.id, 'quarry', 1)
        sim:advance(200)
        local announced = events('job')
        sim:eval('{{name}}', lose[framework], p.id)
        sim:advance(200)
        expect(call('getJob', p.id)):is(nil)
        expect(events('job')):is(announced + 1)
    end)
--@end
--@if licences=yes

    it('gives and takes licences', function()
        if not framework then return end
        expect(call('hasLicence', p.id, 'weapon')):is(false)
        expect(call('giveLicence', p.id, 'weapon')):is(true)
        expect(call('giveLicence', p.id, 'weapon')):is(false)
        expect(call('hasLicence', p.id, 'weapon')):is(true)
        expect(call('takeLicence', p.id, 'weapon')):is(true)
        expect(call('hasLicence', p.id, 'weapon')):is(false)
        expect(call('takeLicence', p.id, 'weapon')):is(false)
    end)
--@end
--@if vehicles=yes

    it('gives vehicles and knows the owner', function()
        if not framework then return end
        local plate = call('giveVehicle', p.id, 'sultan', { garage = 'legion' })
        expect(plate):matches('^%w%w%w%w%w%w%w%w$')
        expect(call('giveVehicle', p.id, 'blista', { plate = plate })):is(false)
        expect(call('giveVehicle', p.id, 'blista', { plate = 'my own' })):is('MY OWN')

        local list = call('vehicles', p.id)
        expect(list):count(2)
        expect(list):has({ plate = plate, stored = true })
        expect(list):has({ plate = 'MY OWN', stored = false })
        expect(call('ownsVehicle', p.id, plate .. ' ')):is(true)
        expect(call('ownsVehicle', p.id, 'my own')):is(true)

        local other = sim:join('Ben'):login{ first = 'Ben' }
        expect(call('ownsVehicle', other.id, plate)):is(false)
    end)
--@end
--@if notify=yes

    it('notifies in the style of the framework', function()
        call('notify', p.id, 'Hello there', 'success')
        sim:advance(200)
        local EVENT = { esx = 'esx:showNotification', qbcore = 'QBCore:Notify', qbox = 'ox_lib:notify', ox = 'ox_lib:notify', nd = 'ox_lib:notify' }
        local first = p:last(EVENT[framework] or '{{name}}:client:notify')
        expect(type(first) == 'table' and (first.description or first.title) or first):is('Hello there')
    end)
--@end
end)

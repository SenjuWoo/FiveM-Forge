describe('usable item', function()
    local sim, p

    before_each(function()
--@if framework=ox
        sim = Sim.new({ items = { { name = '{{item}}', ox = "server = { export = '{{name}}.use' }" } } })
--@else if framework=auto,own
        local core = Sim.new():framework()
        local line = (core == 'ox' or core == 'own') and "server = { export = '{{name}}.use' }" or nil
        sim = Sim.new({ items = { { name = '{{item}}', ox = line } } })
--@else
        sim = Sim.new({ items = { '{{item}}' } })
--@end
        p = sim:join('User')
        p:login({ items = { ['{{item}}'] = 3 } })
        sim:advance(1000)
    end)

    local function armour() return sim:eval('{{name}}', 'return GetPedArmour(GetPlayerPed(...))', p.id) end

    it('takes one and has its effect', function()
        p:use('{{item}}')
        expect(p:items('{{item}}')):is(2)
        expect(armour()):is(100)
    end)

    it('needs a pause between two', function()
        p:use('{{item}}')
        p:use('{{item}}')
        expect(p:items('{{item}}')):is(2)
        sim:advance(10000)
        p:use('{{item}}')
        expect(p:items('{{item}}')):is(1)
    end)
end)

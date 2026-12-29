describe('usable item', function()
    local sim, p

    before_each(function()
--@if framework=ox
        sim = Sim.new({ items = { { name = '{{item}}', ox = "server = { export = '{{name}}.use' }" } } })
--@else if framework=auto,own,standalone
        local core = Sim.new():framework()
        local line = (core == 'ox' or core == 'own') and "server = { export = '{{name}}.use' }" or nil
        sim = Sim.new({ items = { { name = '{{item}}', ox = line } } })
--@else
        sim = Sim.new({ items = { '{{item}}' } })
--@end
        p = Town.person(sim, 'User', { items = { ['{{item}}'] = 3 } })
        sim:advance(1000)
    end)

    local function armour() return sim:eval('{{name}}', 'return GetPedArmour(GetPlayerPed(...))', p.id) end

    it('takes one and has its effect', function()
        Town.use(p, '{{item}}')
        expect(Town.has(p, '{{item}}')):is(2)
        expect(armour()):is(100)
    end)

    it('needs a pause between two', function()
        Town.use(p, '{{item}}')
        Town.use(p, '{{item}}')
        expect(Town.has(p, '{{item}}')):is(2)
        sim:advance(10000)
        Town.use(p, '{{item}}')
        expect(Town.has(p, '{{item}}')):is(1)
    end)
end)

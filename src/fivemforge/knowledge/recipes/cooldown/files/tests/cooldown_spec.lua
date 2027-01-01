describe('cooldowns', function()
    local function left(sim, key) return sim:eval('{{name}}', 'return Cooldown.left(...)', key) end

    it('run out, each by itself, and survive a restart', function()
        local sim = Sim.new()
        expect(left(sim, 'bank')):is(0)
        sim:eval('{{name}}', "Cooldown.start('bank', 600)")
        expect(left(sim, 'bank')):near(600, 2)
        expect(left(sim, 'shop')):is(0)
        sim:advance(500) -- what other parts still ask of the database
        sim:restart('{{name}}')
        sim:advance(500)
        expect(left(sim, 'bank')):near(600, 3)
        sim:kvp('{{name}}')['cooldown:bank'] = sim:eval('{{name}}', 'return os.time()') - 5 -- the clock of the server, not of this PC
        expect(left(sim, 'bank')):is(0)
        sim:restart('{{name}}')
        sim:advance(500)
        expect(sim:kvp('{{name}}')['cooldown:bank']):is(nil)
    end)

    it('can be read by a person', function()
        local sim = Sim.new()
        expect(sim:eval('{{name}}', 'return Cooldown.text(95)')):is('1 min 35 s')
        expect(sim:eval('{{name}}', 'return Cooldown.text(3700)')):is('1 h 1 min')
        expect(sim:eval('{{name}}', 'return Cooldown.text(9)')):is('9 s')
    end)
end)

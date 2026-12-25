describe('gate', function()
    local sim

    local function start(convars) sim = Sim.new({ convars = convars }) end
    local function join(ids) return sim:join({ name = 'Ann', identifiers = ids or { 'license:a', 'license2:b' } }) end

    it('lets a normal player in', function()
        start()
        expect(join():connected()):is(true)
    end)

    it('refuses a player without a licence', function()
        start()
        local reason = join({ 'discord:9' }).refused
        expect(reason).never:is(nil)
        if not sim:framework() then expect(reason):has('no Rockstar licence') end -- a framework may refuse first
    end)

    it('lets in invited players only when the allowlist is on', function()
        start({ ['{{name}}:allowlist'] = 1 })
        expect(join().refused):has('license2:b')
        sim:allow('identifier.license2:b', '{{name}}.join')
        expect(join():connected()):is(true)
    end)

    it('refuses when a check breaks', function()
        start()
        sim:eval('{{name}}', [[Gate.add('broken', function() error('database is down') end)]])
        expect(join().refused):has('could not check')
        expect(sim:log('database is down')):count(1)
    end)

    it('refuses when a check never answers', function()
        start()
        sim:eval('{{name}}', [[Gate.add('slow', function() Wait(3600000) end)]])
        expect(join().refused):has('busy')
    end)
end)

describe('play time', function()
    local sim, p

    before_each(function()
        sim = Sim.new()
        p = sim:join({ name = 'Regular', identifiers = { 'license:abc', 'license2:def' } })
    end)

    local function minutes(player) return sim:export('{{name}}', 'getPlaytime', player.id) end

    it('counts and keeps the minutes of a player who comes back', function()
        sim:advance(125000)
        expect(minutes(p)):is(2)
        p:drop()
        sim:advance(1000)

        local again = sim:join({ name = 'Regular', identifiers = { 'license:abc', 'license2:def' } })
        expect(minutes(again)):is(2)
        expect(minutes(sim:join({ name = 'New', identifiers = { 'license:xyz' } }))):is(0)
    end)

    it('goes on after a restart of the resource', function()
        sim:advance(65000)
        sim:restart('{{name}}')
        expect(minutes(p)):is(1)
        sim:advance(60000)
        expect(minutes(p)):is(2)
    end)

    it('saves before txAdmin stops the server', function()
        sim:advance(65000)
        sim:trigger('txAdmin:events:serverShuttingDown', { delay = 5000 })
        expect(sim:kvp('{{name}}', 'server')['playtime:license2:def']):above(1)
    end)
end)

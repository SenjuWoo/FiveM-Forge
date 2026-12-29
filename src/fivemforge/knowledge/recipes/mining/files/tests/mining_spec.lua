describe('mining', function()
    it('gives something for work with a pickaxe', function()
        local things = { 'stone', 'coal', 'iron_ore', 'gold_ore', 'uncut_ruby' }
        local sim = Town.new({ items = { 'pickaxe', 'stone', 'coal', 'iron_ore', 'gold_ore', 'uncut_ruby' }, config = { mining_server = 'Config.Gather.yield.mining.breaks = 0' } })
        local p = Town.person(sim, 'Miner', { items = { pickaxe = 1 } })
        local spot = sim:eval(RESOURCE, 'return Config.Gather.list.mining.spots[1]')
        p:setCoords(spot.x, spot.y, spot.z)
        sim:advance(1000)
        for _ = 1, 4 do
            p:emit('{{name}}:gather', 'mining', 1)
            sim:advance(12000)
        end
        local got = 0
        for _, item in ipairs(things) do got = got + Town.has(p, item) end
        expect(got):above(3)
    end)
end)

describe('forestry', function()
    it('gives a log for work with an axe, until the tree is gone', function()
        local sim = Town.new({ items = { 'axe', 'wood_log', 'tree_bark' }, config = { forestry_server = 'Config.Gather.yield.forestry.breaks = 0' } })
        local p = Town.person(sim, 'Ann', { items = { axe = 1 } })
        local spot = sim:eval(RESOURCE, 'return Config.Gather.list.forestry.spots[1]')
        p:setCoords(spot.x, spot.y, spot.z)
        sim:advance(1000)
        for _ = 1, 4 do
            p:emit('{{name}}:gather', 'forestry', 1)
            sim:advance(13000)
        end
        expect(Town.has(p, 'wood_log')):is(2)
    end)
end)

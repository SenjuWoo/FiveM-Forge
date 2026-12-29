describe('a delivery round', function()
    it('pays for each parcel and gives the deposit back', function()
        local sim = Town.new({ config = { delivery_server = 'Config.Delivery.parcels = { 2, 2 } Config.Delivery.parcel = { cash = 50 } Config.Delivery.bonus = { cash = 7 } Config.Delivery.deposit = { cash = 100 }' } })
        local p = Town.person(sim, 'Ann', { cash = 100 })
        p:setCoords(153.68, -3211.0, 5.91)
        sim:advance(1200)
        p:emit('{{name}}:missionAsk', 'depot')
        sim:advance(400)
        Screen.pick(p, 'delivery')
        sim:advance(1500)
        expect(Town.money(p, 'cash')):is(0)
        local van
        for _, vehicle in ipairs(sim:entities('vehicle')) do van = vehicle end
        p:enter(van, -1)
        sim:advance(1500)
        for _ = 1, 2 do
            local now = p:last('{{name}}:mission')
            local at = now.place.coords
            p:setCoords(at.x, at.y, at.z) -- the van comes along
            sim:advance(300)
            p:leave()
            p:emit('{{name}}:missionPress', now.run, now.step)
            sim:advance(5000)
            p:enter(van, -1)
            sim:advance(300)
        end
        expect(Town.money(p, 'cash')):is(100)
        local home = sim:eval(RESOURCE, 'return Config.Delivery.van')
        p:setCoords(home.x, home.y, home.z)
        sim:advance(1500)
        expect(Town.money(p, 'cash')):is(207)
    end)
end)

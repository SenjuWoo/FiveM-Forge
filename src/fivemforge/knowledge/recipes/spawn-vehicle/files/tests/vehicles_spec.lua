describe('server vehicles', function()
    local sim, p

    before_each(function()
        sim = Sim.new()
        p = sim:join('Driver'):login():setCoords(-200.0, -1310.0, 31.0)
        sim:advance(500)
    end)

    local function spawn(options)
        return sim:eval('{{name}}', [[return Vehicles.spawn('sultan', vector4(-205.0, -1310.0, 31.3, 0.0), ...)]], options)
    end
--@if keys=none

    it('puts the player at the wheel of a car with a plate of its own', function()
        local vehicle, plate = spawn({ driver = p.id })
        sim:advance(500)
        expect(plate):matches('^RENT%d%d%d%d$')
        expect(sim:eval('{{name}}', 'return GetPedInVehicleSeat(..., -1) == GetPlayerPed(' .. p.id .. ')', vehicle)):is(true)
    end)
--@else

    it('hands out the keys', function()
        sim:eval('{{name}}', [[
            Given = {}
            local real = exports
            exports = setmetatable({}, { __index = function(_, name)
                if name ~= '{{keys}}' then return real[name] end
                return { GiveKeys = function(_, src, what) Given[#Given + 1] = { src, what } end }
            end })
        ]])
--@if keys=qb-vehiclekeys
        local _, plate = spawn({ driver = p.id })
--@else
        local vehicle = spawn({ driver = p.id })
--@end
        sim:advance(500)
--@if keys=qb-vehiclekeys
        expect(sim:eval('{{name}}', 'return Given')):equals({ { p.id, plate } })
--@else
        expect(sim:eval('{{name}}', 'return Given')):equals({ { p.id, vehicle } })
--@end
    end)
--@end

    it('never gives one plate to two cars, even in the same moment', function()
        local plates = sim:eval('{{name}}', [[
            local rolled, plates = { 7, 7, 8 }, {}
            local real = math.random
            math.random = function() return table.remove(rolled, 1) end
            for i = 1, 2 do plates[i] = select(2, Vehicles.spawn('sultan', vector4(-205.0, -1310.0, 31.3, 0.0))) end
            math.random = real
            return plates
        ]])
        expect(plates):equals({ 'RENT0007', 'RENT0008' })
    end)

    it('removes a car nobody uses', function()
        spawn()
        expect(sim:entities('vehicle')):count(1)
        sim:advance(17 * 60000)
        expect(sim:entities('vehicle')):count(0)
    end)

    it('leaves nothing behind when the resource stops', function()
        spawn()
        spawn({ plate = 'OWNER 1' })
        sim:stop('{{name}}')
        sim:advance(200)
        expect(sim:entities('vehicle')):count(0)
    end)
end)

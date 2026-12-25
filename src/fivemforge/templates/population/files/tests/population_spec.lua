describe('the world without what config.lua names', function()
    local sim, vehicles, peds, scenarios, parking

    before_each(function()
        sim = Sim.new({ players = 1, start = false })
        vehicles, peds = sim:watch('SetVehicleModelIsSuppressed'), sim:watch('SetPedModelIsSuppressed')
        scenarios, parking = sim:watch('SetScenarioTypeEnabled'), sim:watch('SetAllVehicleGeneratorsActiveInArea')
        sim:start('{{name}}')
        sim:advance(500)
    end)

    it('is set once and costs nothing afterwards', function()
        local config = sim:eval('{{name}}', 'return Config')
        expect(vehicles):count(#config.vehicles)
        expect(peds):count(#config.peds)
        expect(scenarios):count(#config.scenarios)
        expect(parking):count(#config.noParking)
        sim:advance(5000)
        expect(vehicles):count(#config.vehicles)
        expect(parking):count(#config.noParking)
    end)

    it('gives everything back when the resource stops', function()
        local cars, places = #vehicles, #parking
        sim:stop('{{name}}')
        expect(vehicles):count(2 * cars)
        expect(parking):count(2 * places)
        for i = 1, cars do
            expect(vehicles[i].args[2]):is(true)
            expect(vehicles[cars + i].args[1]):is(vehicles[i].args[1])
            expect(vehicles[cars + i].args[2]):is(false)
        end
        for i = 1, places do
            expect(parking[i].args[7]):is(false)
            expect(parking[places + i].args[7]):is(true)
        end
    end)

    it('has boxes with the lower corner first', function()
        for _, box in ipairs(sim:eval('{{name}}', 'return Config.noParking')) do
            expect(box.from.x):below(box.to.x)
            expect(box.from.y):below(box.to.y)
            expect(box.from.z):below(box.to.z)
        end
    end)
end)

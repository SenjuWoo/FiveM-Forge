describe('handling mode', function()
    local sim, driver, car
    local now ---@type table<string, any> the handling of the car on the client of the driver
    local refreshed ---@type integer

    local STOCK <const> = {
        ['CHandlingData.fTractionCurveMax'] = 2.5, ['CHandlingData.fSteeringLock'] = 35.0, ['CHandlingData.nInitialDriveGears'] = 6,
        ['CHandlingData.vecCentreOfMassOffset'] = vector3(0.0, 0.0, 0.0), ['CCarHandlingData.fCamberFront'] = 0.0,
    }
    local MODES <const> = [[
HandlingModes.stance = { kinds = { automobile = true }, fields = {
    ['CCarHandlingData.fCamberFront'] = -0.1, nInitialDriveGears = 7, vecCentreOfMassOffset = vector3(0.0, 0.0, -0.1),
    fTractionCurveMax = function(own) return own * 2 end,
} }
HandlingModes.drift = { kinds = { automobile = true }, fields = { fTractionCurveMax = function(own) return own * 0.5 end, fSteeringLock = 50 } }
HandlingModes.wheelie = { kinds = { bike = true }, fields = { fSteeringLock = 40.0 } }
]]

    local function set(mode)
        local done = sim:eval('{{name}}', 'return HandlingMode.set(...)', car, mode)
        sim:advance(200)
        return done
    end

    local function value(name) return now['CHandlingData.' .. name] end
    local function expectStock() expect(now):equals(STOCK) end

    before_each(function()
        now, refreshed = {}, 0
        for name, value in pairs(STOCK) do now[name] = value end
        sim = Sim.new({ files = { ['{{name}}/shared/handling_modes.lua'] = function(text) return text .. MODES end } })
        for _, kind in ipairs({ 'Float', 'Int', 'Vector' }) do -- the game's part
            sim:mock('GetVehicleHandling' .. kind, function(_, class, field) return now[class .. '.' .. field] end, 'client')
            sim:mock('SetVehicleHandling' .. kind, function(_, class, field, x, y, z) now[class .. '.' .. field] = y and vector3(x, y, z) or x end, 'client')
        end
        sim:mock('ModifyVehicleTopSpeed', function() refreshed = refreshed + 1 end, 'client')
        driver = sim:join('Driver'):login():setCoords(0.0, 0.0, 70.0)
        car = sim:eval('{{name}}', [[
            local car = CreateVehicleServerSetter(`sultan`, 'automobile', 0.0, 0.0, 70.0, 0.0)
            SetPedIntoVehicle(GetPlayerPed(...), car, -1)
            return car
        ]], driver.id)
        sim:advance(500)
    end)

    it('changes the car once', function()
        expect(set('drift')):is(true)
        expect(value('fTractionCurveMax')):is(1.25)
        expect(value('fSteeringLock')):is(50.0)
        set('drift')
        expect(value('fTractionCurveMax')):is(1.25)
        expect(refreshed):is(1)
    end)

    it('is applied by every player who sees the car, late ones too', function()
        sim:join('Beside'):login():setCoords(2.0, 0.0, 70.0)
        sim:advance(500)
        set('drift')
        expect(refreshed):is(2)
        sim:join('Later'):login():setCoords(2.0, 2.0, 70.0)
        sim:advance(1000)
        expect(refreshed >= 3):is(true) -- a car that is there at the start can be told twice
    end)

    it('reaches every class and kind of field', function()
        set('stance')
        expect(now['CCarHandlingData.fCamberFront']):is(-0.1)
        expect(value('nInitialDriveGears')):is(7)
        expect(value('vecCentreOfMassOffset')):equals(vector3(0.0, 0.0, -0.1))
        set('drift') -- from the car's own values, not from those of the mode before
        expect(value('fTractionCurveMax')):is(1.25)
        expect(now['CCarHandlingData.fCamberFront']):is(0.0)
        set(nil)
        expectStock()
    end)

    it('is over when the driver gets out', function()
        set('drift')
        driver:leave()
        sim:advance(1000)
        expectStock()
    end)

    it('is over when the resource stops', function()
        set('stance')
        sim:stop('{{name}}')
        expectStock()
    end)

    it('refuses what does not fit', function()
        expect(set('warp')):is(false)
        expect(set('wheelie')):is(false)
        expect(sim:eval('{{name}}', 'return HandlingMode.set(0, ...)', 'drift')):is(false)
        expectStock()
    end)

    it('listens to the driver only', function()
        local passenger = sim:join('Passenger'):login():setCoords(2.0, 0.0, 70.0)
        passenger:enter(driver:entity().vehicle, 0)
        passenger:command('drivemode drift')
        sim:advance(200)
        expect(refreshed):is(0)
        passenger:drop() -- `now` holds the values of one client
        driver:command('drivemode drift')
        sim:advance(200)
        expect(value('fSteeringLock')):is(50.0)
        driver:command('drivemode')
        sim:advance(200)
        expectStock()
    end)
end)

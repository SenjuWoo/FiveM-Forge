local sim, player, car

before_each(function()
    sim = Sim.new()
    player = sim:join('Ann'):allow('command.{{ident}}')
    sim:advance(500)
    car = nil
end)

local function run(line)
    player:command('{{ident}} ' .. line)
    sim:advance(500)
end

local function drive()
    run('car sultan')
    car = sim:entities('vehicle')[1]
end

it('puts the admin into the vehicle and replaces it the next time', function()
    drive()
    expect(car.model):is(`sultan`)
    expect(player:entity().vehicle):is(car)
    run('car bati bike')
    expect(sim:entities('vehicle')):count(1)
    expect(sim:entities('vehicle')[1].model):is(`bati`)
end)

it('is closed for everyone else', function()
    sim:join('Ben'):command('{{ident}} car sultan')
    sim:advance(500)
    expect(sim:entities('vehicle')):count(0)
end)

it('refuses an unknown type', function()
    run('car sultan spaceship')
    expect(sim:entities('vehicle')):count(0)
end)

it('takes the vehicle away when the player leaves and when it stops', function()
    drive()
    player:drop()
    sim:advance(500)
    expect(sim:entities('vehicle')):count(0)
    player = sim:join('Cid'):allow('command.{{ident}}')
    sim:advance(500)
    drive()
    sim:stop('{{name}}')
    expect(sim:entities('vehicle')):count(0)
end)

it('times the sprint', function()
    drive()
    car.velocity = vector3(0.0, 0.0, 0.0)
    player:command('{{ident}} accel')
    sim:advance(500)
    for second = 1, 12 do
        car.velocity = vector3(0.0, math.min(second * 5.0, 50.0), 0.0) -- 18 km/h more every second, 180 at the end
        sim:advance(1000)
    end
    sim:advance(5000)
    expect(sim:log('0%-100 km/h')):count(1)
    expect(sim:log('top speed 180%.0')):count(1)
end)

it('changes handling, puts it back and prints the command to keep it', function()
    drive()
    local fields = { fMass = 1400.0, fBrakeForce = 0.4 }
    player:mock('GetVehicleHandlingFloat', function(_, _, field) return fields[field] end)
    player:mock('SetVehicleHandlingFloat', function(_, _, field, value) fields[field] = value end)
    local refreshed = 0
    player:mock('ModifyVehicleTopSpeed', function() refreshed = refreshed + 1 end)
    run('set fMass *1.5')
    run('set fBrakeForce=0.9')
    expect(fields.fMass):near(2100.0)
    expect(fields.fBrakeForce):near(0.9)
    run('save')
    expect(sim:log('%-%-set fBrakeForce=0.9 %-%-set fMass=2100')):count(1)
    run('reset')
    expect(fields):equals({ fMass = 1400.0, fBrakeForce = 0.4 })
    expect(refreshed, 'once per change, not once per field: each call adds to the top speed'):is(3)
end)

it('explains wrong input instead of failing', function()
    run('accel')
    drive()
    for _, line in ipairs({ '', 'fly', 'set', 'set fMass', 'set fMass heavy', 'set mass 5', 'set fMass *', 'set fMass=', 'reset', 'save' }) do run(line) end
    expect(sim:errors()):count(0)
end)

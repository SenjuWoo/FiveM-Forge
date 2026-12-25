local sim, ann, bob
local R <const> = 'simulator'
local CAR <const> = "CreateVehicleServerSetter(`sultan`, 'automobile', 0.0, 0.0, 70.0, 0.0)"
local OLD <const> = 'CreateVehicle(`sultan`, 0.0, 0.0, 70.0, 0.0, true, true)'

local function server(code, ...) return sim:eval(R, code, ...) end

before_each(function()
    sim = Sim.new()
    ann, bob = sim:join('Ann'):setCoords(0.0, 0.0, 70.0), sim:join('Bob'):setCoords(1000.0, 0.0, 70.0)
end)

describe('entities of the server', function()
    it('exist at once with a server setter', function()
        expect(server(('local h = %s return DoesEntityExist(h)'):format(CAR))):truthy()
        sim:advance(200)
        expect(server('return Seen')):equals({ { 'serverEntityCreated', true } })
    end)

    it('come later through a client, and not at all without one', function()
        expect(server(('Car = %s return DoesEntityExist(Car)'):format(OLD))):falsy()
        sim:advance(200)
        expect(server('return DoesEntityExist(Car)')):truthy()
        expect(server('return Seen')):equals({ { 'entityCreating', true }, { 'entityCreated', true } })
        ann:drop()
        bob:drop()
        expect(server('return ' .. OLD)):is(0)
    end)

    it('belong to the nearest player in range, who then gets their state', function()
        server(('Car = %s'):format(CAR))
        sim:advance(200)
        expect(server('return NetworkGetEntityOwner(Car)')):is(ann.id)
        server("Entity(Car).state:set('order', 'wait', true)")
        sim:advance(200)
        expect(ann:eval(R, 'return Mine')):is('wait')
        expect(bob:eval(R, 'return Mine')):is(nil)

        ann:setCoords(3000.0, 0.0, 70.0)
        bob:setCoords(5.0, 0.0, 70.0)
        sim:advance(200)
        expect(server('return NetworkGetEntityOwner(Car)')):is(bob.id)
    end)

    it('have the population type of their maker', function()
        local walker = sim:spawn('ped', 'a_m_m_business_01', vec3(1.0, 0.0, 70.0), { population = 5 })
        expect(server('return GetEntityPopulationType(NetworkGetEntityFromNetworkId(...))', walker.net)):is(5)
        expect(server(('return GetEntityPopulationType(%s)'):format(CAR))):is(7)
        expect(server('return GetEntityPopulationType(CreateObjectNoOffset(`prop_table_03`, 0.0, 0.0, 70.0, true, true, false))')):is(0)
    end)

    it('are removed when a client makes them under lockdown', function()
        server("SetRoutingBucketEntityLockdownMode(0, 'strict')")
        ann:eval(R, 'CreateThread(MakeCar)')
        sim:advance(500)
        expect(sim:entities('vehicle')):count(0)
        expect(sim:warnings('entity lockdown is strict')):count(1)
    end)
end)

it('knows which peds are players', function()
    expect(server('return IsPedAPlayer(GetPlayerPed(...))', ann.id)):truthy()
    expect(ann:eval(R, 'return IsPedAPlayer(PlayerPedId()) and IsPedHuman(PlayerPedId())')):truthy()
    expect(ann:eval(R, "local ok, hash = AddRelationshipGroup('GUARDS') return ok and hash == `GUARDS`")):truthy()
end)

describe('connecting', function()
    it('checks the rights of a player who has only a temporary id', function()
        sim = Sim.new{ convars = { ['sim:gate'] = '10' } }
        local cat = sim:join('Cat')
        expect(cat.refused):has('not on the list')
        expect(function() cat:login() end):fails('refused')
        sim:allow('group.admin', 'sim.join')
        expect(sim:join{ name = 'Dan', groups = { 'admin' } }.refused):is(nil)
    end)

    it('waits for a slow check', function()
        sim = Sim.new{ convars = { ['sim:gate'] = '90000' } }
        sim:allow('builtin.everyone', 'sim.join')
        expect(sim:join('Eve').refused):is(nil)
    end)
end)

describe('helpers of a spec', function()
    it('replaces a file for one test', function()
        expect(server('return Price')):is(10)
        sim = Sim.new{ files = { ['simulator/config.lua'] = 'Price = 3' } }
        expect(server('return Price')):is(3)
        sim = Sim.new{ files = { ['simulator/config.lua'] = function(old) return old .. '\nPrice = Price * 2' end } }
        expect(server('return Price')):is(20)
    end)

    it('does something while time passes', function()
        local at
        local start = sim:time()
        sim:after(300, function() at = sim:time() end)
        sim:advance(1000)
        expect(at - start):near(300, 20)
    end)

    it('floods with events in one moment', function()
        ann:flood(25, 'sim:add', 2)
        sim:advance(200)
        expect(server('return Total')):is(50)
    end)

    it('finds web requests by address', function()
        sim:http('one%.example', { status = 200, body = 'a' })
        sim:http('two%.example', { status = 404, body = 'gone', headers = { a = 'b' } })
        server("PerformHttpRequest('https://one.example/', function() end)")
        server("PerformHttpRequest('https://two.example/', function(status, body, headers) Got = { status, body == nil, next(headers) == nil } end)")
        sim:advance(1000)
        expect(sim:requests('two%.example')):count(1)
        expect(sim:requests('%.example')):count(2)
        expect(server('return Got')):equals({ 404, true, true })
    end)

    it('expects errors and unhandled events by name', function()
        ann:emit('sim:crash')
        ann:emit('sim:nobody')
        sim:advance(200)
        expect(sim:errors('wanted crash')):count(1)
        expect(sim:unhandled('sim:nobody')):count(1)
    end)

    it('unloads the resource of one player only', function()
        ann:unload(R)
        expect(function() ann:eval(R, 'return 1') end):fails('')
        expect(bob:eval(R, 'return 1')):is(1)
    end)

    it('lists the blips of a resource', function()
        ann:eval(R, 'SetBlipSprite(AddBlipForCoord(1.0, 2.0, 3.0), 52)')
        expect(ann:blips(R)):count(1)
        expect(bob:blips(R)):count(0)
    end)
end)

it('resolves text entries', function()
    ann:eval(R, 'CreateThread(Help)')
    sim:advance(100)
    expect(ann:texts('help')):has('Press it')
    expect(ann:eval(R, "return GetLabelText('SIM_HELP')")):is('Press it')
    expect(ann:eval(R, "return GetLabelText('SIM_NOTHING')")):is('NULL')
    expect(ann:eval(R, 'return GetStreetNameFromHashKey(GetStreetNameAtCoord(0.0, 0.0, 0.0))')):is('Test Street')
end)

it('has matchers that work with a dot and a colon, and names an unknown one', function()
    expect(1).is(1)
    expect({ 'a long line of text' }):has('long line')
    expect(1).never:is(2)
    expect(function() expect(1):isnt(2) end):fails('isnt')
end)

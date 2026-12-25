-- How entities behave between server and clients. Every rule is from ServerGameState.cpp and ServerRPC.cpp of citizenfx/fivem.
local R <const> = 'network'
local HERE <const> = vector3(0.0, 0.0, 70.0)
local FAR <const> = vector3(3000.0, 0.0, 70.0)
local CAR <const> = "CreateVehicleServerSetter(`sultan`, 'automobile', 0.0, 0.0, 70.0, 0.0)"
local PED <const> = 'CreatePed(4, `s_m_y_cop_01`, 0.0, 0.0, 70.0, 0.0, true, true)'
local sim, ann, bob

local function server(code, ...) return sim:eval(R, code, ...) end
local function world(convars)
    sim = Sim.new{ convars = convars }
    ann, bob = sim:join{ name = 'Ann', coords = HERE }, sim:join{ name = 'Bob', coords = FAR }
end
local function client(player, code)
    player:eval(R, ('CreateThread(function() %s end)'):format(code))
    sim:advance(500)
end

before_each(function() world() end)

describe('creating on the server', function()
    it('has peds, vehicles and props of the setters at once, with an event of their own', function()
        for _, make in ipairs({ PED, CAR, 'CreateObjectNoOffset(`prop_table_03`, 0.0, 0.0, 70.0, true, true, false)' }) do
            expect(server(('return DoesEntityExist(%s)'):format(make)), make):truthy()
        end
        sim:advance(200)
        expect(server('return Seen')):equals({ 'serverEntityCreated', 'serverEntityCreated', 'serverEntityCreated' })
    end)

    it('needs no player for the setters', function()
        ann:drop()
        bob:drop()
        expect(server(('return DoesEntityExist(%s)'):format(PED))):truthy()
        expect(server(('return DoesEntityExist(%s)'):format(CAR))):truthy()
    end)

    it('asks the nearest client for CreateObject and CreateVehicle', function()
        for _, make in ipairs({ 'CreateObject(`prop_table_03`, 2990.0, 0.0, 70.0, true, true, false)', 'CreateVehicle(`sultan`, 2990.0, 0.0, 70.0, 0.0, true, true)' }) do
            expect(server(('Thing = %s return DoesEntityExist(Thing)'):format(make)), make):falsy()
            sim:advance(200)
            expect(server('return DoesEntityExist(Thing), NetworkGetFirstEntityOwner(Thing)')):truthy()
            expect((select(2, server('return DoesEntityExist(Thing), NetworkGetFirstEntityOwner(Thing)')))):is(bob.id)
        end
        expect(server('return Seen')):equals({ 'entityCreating', 'entityCreated', 'entityCreating', 'entityCreated' })
    end)

    it('gets nothing from those two with nobody online', function()
        ann:drop()
        bob:drop()
        expect(server('return CreateObject(`prop_table_03`, 0.0, 0.0, 70.0, true, true, false)')):is(0)
        expect(server('return CreateVehicle(`sultan`, 0.0, 0.0, 70.0, 0.0, true, true)')):is(0)
    end)

    it('puts a ped into a vehicle through a client', function()
        server(('Car = %s Driver = CreatePedInsideVehicle(Car, 4, `s_m_y_cop_01`, -1, true, true)'):format(CAR))
        expect(server('return DoesEntityExist(Driver)')):falsy()
        sim:advance(200)
        expect(server('return GetPedInVehicleSeat(Car, -1) == Driver')):is(true)
    end)
end)

describe('population type', function()
    it('is 7 for scripts, the type of the game for its own, and 0 for every object', function()
        expect(server(('return GetEntityPopulationType(%s)'):format(CAR))):is(7)
        local walker = ann:create('ped', 'a_m_m_business_01', HERE, { population = 5 })
        local crate = ann:create('object', 'prop_box_wood01a', HERE)
        expect(server('return GetEntityPopulationType(NetworkGetEntityFromNetworkId(...))', walker.net)):is(5)
        expect(server('return GetEntityPopulationType(NetworkGetEntityFromNetworkId(...))', crate.net)):is(0)
    end)
end)

describe('entity lockdown', function()
    -- mode -> what stays: a vehicle of a client script, a pedestrian of the game, a broken map prop, one that exploded
    local STAYS <const> = {
        inactive = { true, true, true, true },
        no_dummy = { true, true, false, true },
        relaxed = { false, true, false, true },
        strict = { false, false, false, true },
    }
    local function tried()
        return {
            ann:create('vehicle', 'sultan', HERE) ~= nil,
            ann:create('ped', 'a_m_m_business_01', HERE, { population = 5 }) ~= nil,
            ann:create('object', 'prop_streetlight_01', HERE, { brokenProp = true }) ~= nil,
            ann:create('object', 'prop_streetlight_01', HERE, { brokenProp = true, exploded = true }) ~= nil,
        }
    end

    it('deletes by mode what a client made', function()
        for mode, stays in pairs(STAYS) do
            world({ sv_entityLockdown = mode })
            expect(tried(), mode):equals(stays)
        end
    end)

    it('goes by the bucket before the convar', function()
        world({ sv_entityLockdown = 'strict' })
        server("SetRoutingBucketEntityLockdownMode(0, 'inactive')")
        expect(ann:create('vehicle', 'sultan', HERE)):exists()
        server("SetRoutingBucketEntityLockdownMode(7, 'relaxed') SetPlayerRoutingBucket(...  , 7)", bob.id)
        expect(bob:create('vehicle', 'sultan', FAR)):is(nil)
    end)

    it('never touches what the server made, nor what is not networked', function()
        world({ sv_entityLockdown = 'strict' })
        server(('Car = %s Old = CreateVehicle(`sultan`, 0.0, 0.0, 70.0, 0.0, true, true)'):format(CAR))
        client(ann, 'Preview = MakeCar(false)')
        expect(server('return DoesEntityExist(Car) and DoesEntityExist(Old)')):truthy()
        expect(ann:eval(R, 'return DoesEntityExist(Preview)')):truthy()
    end)

    it('raises no entityCreating for what it deletes', function()
        world({ sv_entityLockdown = 'relaxed' })
        client(ann, 'MakeCar(true)')
        expect(server('return Seen')):equals({})
        expect(sim:entities('vehicle')):count(0)
        expect(sim:warnings('entity lockdown is relaxed')):count(1)
    end)

    it('ignores a mode the server does not know, and says so here', function()
        server("SetRoutingBucketEntityLockdownMode(0, 'full')")
        expect(ann:create('vehicle', 'sultan', HERE)):exists()
        expect(sim:warnings('full is no entity lockdown mode')):count(1)
        world({ gamename = 'gta5enhanced', sv_entityLockdown = 'full' })
        expect(tried()):equals({ false, false, false, false })
    end)

    it('is strict without population for clients and control requests, not for new entities', function()
        world({ sv_filterRequestControl = '2' })
        server(('SetRoutingBucketPopulationEnabled(0, false) Car = %s'):format(CAR))
        expect(ann:create('vehicle', 'sultan', HERE)):exists()
        bob:setCoords(10.0, 0.0, 70.0)
        client(bob, 'NetworkRequestControlOfNetworkId(' .. server('return NetworkGetNetworkIdFromEntity(Car)') .. ')')
        expect(server('return NetworkGetEntityOwner(Car)')):is(ann.id)
        expect(sim:warnings('lockdown is strict')):count(1)
    end)
end)

it('lets entityCreating refuse what a client made', function()
    server("AddEventHandler('entityCreating', function(entity) if GetEntityModel(entity) == `rhino` then CancelEvent() end end)")
    expect(ann:create('vehicle', 'rhino', HERE)):is(nil)
    expect(ann:create('vehicle', 'sultan', HERE)):exists()
end)

describe('a native the server sends to the owner', function()
    it('runs there, one way later', function()
        server(('Ped = %s'):format(PED))
        sim:advance(100)
        expect(server('SetPedArmour(Ped, 50) return GetPedArmour(Ped)')):is(0)
        sim:advance(100)
        expect(server('return GetPedArmour(Ped)')):is(50)
    end)

    it('reaches that one client only, with its own handles', function()
        local got = {}
        ann:mock('TaskCombatPed', function(ped, target) got[#got + 1] = { ped, target } end)
        server(('Ped = %s TaskCombatPed(Ped, GetPlayerPed(...), 0, 16)'):format(PED), ann.id)
        sim:advance(200)
        expect(#got):is(1)
        expect(ann:eval(R, 'return NetworkGetNetworkIdFromEntity(...)', got[1][1])):is(server('return NetworkGetNetworkIdFromEntity(Ped)'))
        expect(ann:eval(R, 'return PlayerPedId()')):is(got[1][2])
    end)

    it('waits for the first owner when there is none', function()
        ann:setCoords(-3000.0, 0.0, 70.0)
        server(('Ped = %s'):format(PED))
        expect(server('return NetworkGetEntityOwner(Ped)')):is(-1)
        server('GiveWeaponToPed(Ped, `WEAPON_PISTOL`, 30, false, true)')
        sim:advance(60000)
        expect(server('return GetSelectedPedWeapon(Ped) == `WEAPON_PISTOL`')):falsy()
        bob:setCoords(20.0, 0.0, 70.0)
        sim:advance(200)
        expect(server('return GetSelectedPedWeapon(Ped) == `WEAPON_PISTOL`')):truthy()
    end)

    it('is not repeated for the next owner', function()
        local calls = 0
        sim:mock('TaskHandsUp', function() calls = calls + 1 end, 'client')
        server(('Ped = %s'):format(PED))
        sim:advance(100)
        server('TaskHandsUp(Ped, -1, 0, -1, false)')
        sim:advance(100)
        ann:setCoords(-3000.0, 0.0, 70.0)
        bob:setCoords(20.0, 0.0, 70.0)
        sim:advance(1000)
        expect(server('return NetworkGetEntityOwner(Ped)')):is(bob.id)
        expect(calls):is(1)
    end)

    it('is lost when the owner leaves before it arrives', function()
        server(('Ped = %s'):format(PED))
        sim:advance(100)
        server('SetPedArmour(Ped, 50)')
        ann:drop()
        sim:advance(1000)
        expect(server('return GetPedArmour(Ped)')):is(0)
    end)

    it('goes to the client that is asked to create the vehicle', function()
        server("Car = CreateVehicle(`sultan`, 0.0, 0.0, 70.0, 0.0, true, true) SetVehicleNumberPlateText(Car, 'FORGE 1')")
        sim:advance(200)
        expect(server('return GetVehicleNumberPlateText(Car)')):has('FORGE 1')
    end)

    it('is dropped for a thing that does not exist', function()
        server('SetPedArmour(4711, 50) SetPlayerModel(99, `s_m_y_cop_01`)')
        sim:advance(200)
        expect(sim:warnings('SetPedArmour got 4711')):count(1)
        expect(sim:warnings('SetPlayerModel got 99')):count(1)
    end)
end)

describe('ownership', function()
    it('ends for a thing of the server that nobody sees, and starts again', function()
        server(('Car = %s'):format(CAR))
        expect(server('return NetworkGetEntityOwner(Car)')):is(ann.id)
        ann:setCoords(-3000.0, 0.0, 70.0)
        expect(server('return NetworkGetEntityOwner(Car)')):is(-1)
        bob:setCoords(20.0, 0.0, 70.0)
        expect(server('return NetworkGetEntityOwner(Car)')):is(bob.id)
        expect(server('return NetworkGetFirstEntityOwner(Car)')):is(ann.id)
    end)

    it('does not end with height: only the distance on the map counts', function()
        server(('Car = %s'):format(CAR))
        ann:setCoords(300.0, 0.0, 1500.0)
        expect(server('return NetworkGetEntityOwner(Car)')):is(ann.id)
        client(ann, 'Sees = NetworkDoesNetworkIdExist(' .. server('return NetworkGetNetworkIdFromEntity(Car)') .. ')')
        expect(ann:eval(R, 'return Sees')):truthy()
    end)

    it('ends in another bucket', function()
        server(('Car = %s SetEntityRoutingBucket(Car, 3)'):format(CAR))
        expect(server('return NetworkGetEntityOwner(Car)')):is(-1)
        server('SetPlayerRoutingBucket(..., 3)', ann.id)
        expect(server('return NetworkGetEntityOwner(Car)')):is(ann.id)
    end)

    it('decides what is left when a player goes', function()
        server(('Kept = %s'):format(CAR))
        local alone = ann:create('vehicle', 'sultan', HERE)
        local pinned = ann:create('vehicle', 'sultan', HERE)
        local bound = ann:create('vehicle', 'sultan', FAR)
        server('SetEntityOrphanMode(NetworkGetEntityFromNetworkId(...), 2)', pinned.net)
        server('SetEntityOrphanMode(NetworkGetEntityFromNetworkId(...), 1)', bound.net)
        local taken = ann:create('vehicle', 'sultan', FAR)
        ann:drop()
        sim:advance(200)
        expect(server('return DoesEntityExist(Kept)'), 'of the server'):truthy()
        expect(alone.deleted, 'nobody near'):is(true)
        expect(pinned.deleted, 'orphan mode 2'):is(nil)
        expect(bound.deleted, 'orphan mode 1'):is(true)
        expect(taken.deleted, 'somebody near'):is(nil)
    end)
end)

describe('sv_protectServerEntities', function()
    local function deleted(convars)
        world(convars)
        server(('Car = %s'):format(CAR))
        sim:advance(100)
        client(ann, 'DeleteEntity(NetworkGetEntityFromNetworkId(' .. server('return NetworkGetNetworkIdFromEntity(Car)') .. '))')
        return not server('return DoesEntityExist(Car)')
    end

    it('is off by default: the owner may delete what the server made', function() expect(deleted()):is(true) end)
    it('keeps it when on', function()
        expect(deleted({ sv_protectServerEntities = 'true' })):is(false)
        expect(sim:warnings('sv_protectServerEntities')):count(1)
    end)
    it('does nothing on Enhanced', function() expect(deleted({ sv_protectServerEntities = 'true', gamename = 'gta5enhanced' })):is(true) end)
    it('does not cover what clients made', function()
        world({ sv_protectServerEntities = 'true' })
        client(ann, 'DeleteEntity(MakeCar(true))')
        expect(sim:entities('vehicle')):count(0)
    end)
end)

describe('sv_filterRequestControl', function()
    ---Bob asks for a car Ann owns; true when he gets it.
    local function gets(mode, driven, old, prepare)
        world({ sv_filterRequestControl = mode })
        server(('Car = %s %s'):format(CAR, prepare or ''))
        sim:advance(100)
        if driven then ann:enter(sim:entities('vehicle')[1]) end
        if old then sim:advance(31000) end
        bob:setCoords(50.0, 0.0, 70.0)
        client(bob, 'NetworkRequestControlOfNetworkId(' .. server('return NetworkGetNetworkIdFromEntity(Car)') .. ')')
        sim:warnings('refused')
        return server('return NetworkGetEntityOwner(Car)') == bob.id
    end

    it('refuses by mode, driver and age', function()
        --   mode     empty+new  empty+old  driven+new  driven+old
        for mode, want in pairs({
            ['0'] = { true, true, true, true },
            ['1'] = { true, true, true, false },
            ['2'] = { true, true, false, false },
            ['-1'] = { true, true, false, false },
            ['3'] = { true, false, false, false },
            ['4'] = { false, false, false, false },
        }) do
            expect({ gets(mode, false, false), gets(mode, false, true), gets(mode, true, false), gets(mode, true, true) }, mode):equals(want)
        end
    end)

    it('lets one entity through with SetEntityIgnoreRequestControlFilter', function()
        expect(gets('4', true, true, 'SetEntityIgnoreRequestControlFilter(Car, true)')):is(true)
    end)

    it('counts strict lockdown for every mode but 0', function()
        expect(gets('1', false, false, "SetRoutingBucketEntityLockdownMode(0, 'strict')")):is(false)
        expect(gets('0', false, false, "SetRoutingBucketEntityLockdownMode(0, 'strict')")):is(true)
    end)

    it('never hands over the ped of a player', function()
        bob:setCoords(20.0, 0.0, 70.0)
        client(bob, 'NetworkRequestControlOfEntity(GetPlayerPed(GetPlayerFromServerId(' .. ann.id .. ')))')
        expect(server('return NetworkGetEntityOwner(GetPlayerPed(...))', ann.id)):is(ann.id)
        expect(sim:warnings('the entity is a player')):count(1)
    end)
end)

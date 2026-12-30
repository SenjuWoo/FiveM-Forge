-- The probe in a game that has everything the list names, then with one thing wrong at a time.
local RESOURCE = 'probed'
local YES, NO, STOP = 246, 249, 178

local first, walked, station -- the tester, where the walk ended, what the radio plays

local LOADING = { 'HasModelLoaded', 'HasWeaponAssetLoaded', 'HasAnimDictLoaded', 'HasNamedPtfxAssetLoaded', 'HasStreamedTextureDictLoaded' }

local function good(sim)
    walked, station = nil, nil
    local function yes() return 1 end
    for _, native in ipairs(LOADING) do sim.world.mocks.client[native] = nil end -- as in the game: 30 ms after the request
    local asked = sim:watch('RequestModel')
    sim:mock('HasModelLoaded', function(hash)
        if hash == joaat('their_prop') then return 1 end -- the map asks for this one
        for _, call in ipairs(asked) do
            if call.args[1] == hash and call.id == sim.world.mockRealm.id and sim:time() - call.t >= 30 then return 1 end
        end
        return false
    end)
    sim:mock('SetModelAsNoLongerNeeded', function() end)
    for _, native in ipairs({
        'IsModelInCdimage', 'IsThisModelACar', 'IsInteriorReady', 'HaveAllStreamingRequestsCompleted', 'IsWeaponValid',
        'HasPedGotWeapon', 'DoesWeaponTakeWeaponComponent', 'RequestScriptAudioBank', 'DoesAnimDictExist',
        'IsEntityPlayingAnim', 'DoesParticleFxLoopedExist', 'StartParticleFxNonLoopedAtCoord',
    }) do
        sim:mock(native, yes)
    end
    sim:mock('GetCurrentServerEndpoint', '127.0.0.1:30120')
    sim:mock('IsModelAVehicle', function(hash) return hash == joaat('mycar') and 1 or false end)
    sim:mock('IsModelAPed', function(hash) return hash == joaat('myped') and 1 or false end)
    sim:mock('GetVehicleHandlingFloat', 1500.0)
    sim:mock('GetVehicleModelNumberOfSeats', 4)
    sim:mock('GetDisplayNameFromVehicleModel', 'MYCAR')
    sim:mock('GetLabelText', 'My Car')
    sim:mock('GetNumVehicleMods', 2)
    sim:mock('SetVehicleForwardSpeed', function()
        local car = sim:entities('vehicle')[1]
        car.pos = car.pos + vector3(0.0, 8.0, 0.0)
    end)
    sim:mock('GetModelDimensions', function() return vector3(-0.5, -0.5, 0.0), vector3(0.5, 0.5, 1.0) end)
    sim:mock('StartExpensiveSynchronousShapeTestLosProbe', 9)
    sim:mock('GetShapeTestResult', function()
        local prop = sim:entities('object')[1]
        return 2, 1, vector3(0.0, 0.0, 0.0), vector3(0.0, 0.0, 1.0), prop and sim.world:handle(sim.world.mockRealm, prop) or 0
    end)
    sim:mock('GetInteriorAtCoords', 77)
    sim:mock('GetInteriorRoomCount', 3)
    sim:mock('GetInteriorPortalCount', 1)
    sim:mock('GetRoomKeyFromEntity', joaat('main'))
    sim:mock('GetNumberOfPedCollectionDrawableVariations', 2)
    sim:mock('GetNumberOfPedCollectionPropDrawableVariations', 1)
    sim:mock('GetCurrentPedWeaponEntityIndex', 5)
    sim:mock('GetWeaponDamage', 30.0)
    sim:mock('HasSoundFinished', false)
    sim:mock('GetAnimDuration', 2.0)
    sim:mock('StartParticleFxLoopedAtCoord', 12)
    sim:mock('GetTextureResolution', function() return vector3(256.0, 256.0, 0.0) end)
    sim:mock('ActivatePhysics', function()
        local prop = sim:entities('object')[1]
        prop.pos = prop.pos - vector3(0.0, 0.0, 0.3) -- falls
    end)
    sim:mock('SetEntityVelocity', function()
        local prop = sim:entities('object')[1]
        prop.pos = prop.pos + vector3(2.0, 0.0, 0.0)
    end)
    sim:mock('TaskGoStraightToCoord', function(_, x, y, z)
        walked = vector3(x, y, z)
        first:setCoords(walked)
    end)
    sim:mock('GetInteriorFromEntity', function() return walked and 77 or 0 end)
    sim:mock('SetVehRadioStation', function(_, name) station = name end)
    sim:mock('GetPlayerRadioStationName', function() return station or 'OFF' end)
    sim:mock('GetAudibleMusicTrackTextId', 9001)
    sim:mock('SendNuiMessage', function(text)
        local message = json.decode(text)
        if not message.id then return end
        local answer = {
            id = message.id, width = 1920, height = 1080, picture = true, browser = 144, view = true, why = '320 x 180',
            image = 'data:image/jpeg;base64,/9j/4AAQSkZJRg==',
        }
        sim:after(50, function() first:nui(message.shot and 'shot' or 'page', answer, RESOURCE) end)
    end)
end

local function world(changes)
    return Sim.new({
        setup = function(sim)
            good(sim)
            for native, value in pairs(changes or {}) do sim:mock(native, value) end
        end,
        convars = { sv_maxClients = '8' },
    })
end

local function tester(sim, who)
    first = sim:join(who)
    return first
end

local function result(sim)
    local text = sim:file(RESOURCE, 'result.json')
    return text and json.decode(text)
end

local function failed(steps)
    local out = {}
    for _, step in ipairs(steps) do if not step.ok then out[#out + 1] = ('%s: %s %s'):format(step.kind, step.step, step.value or '') end end
    return out
end

local function measured(sim)
    return sim:waitFor(function()
        local r = result(sim)
        return r and r.measured
    end, 200000)
end

local function pictured(sim)
    sim:waitFor(function() return #sim:log('PROBE|-|-|pictured') > 0 end, 200000)
    sim:advance(1000)
end

describe('a run on a test server', function()
    it('measures everything, asks for every asset and writes the result', function()
        local sim = world()
        local p = tester(sim, 'Ann')
        measured(sim)
        local r = result(sim)
        expect(failed(r.steps)):count(0)
        expect(r.finished):is(false)
        expect(r.resource):is(RESOURCE)
        expect(r.about.what):is('golden')
        local seen = {}
        for _, step in ipairs(r.steps) do seen[step.kind] = true end
        for _, kind in ipairs({ 'car', 'prop', 'placed', 'interior', 'clothing', 'weapon', 'sound', 'anim', 'effect', 'texture', 'ped', 'tattoo', 'radio', 'page' }) do
            expect(seen[kind], kind):is(true)
        end

        pictured(sim)
        local questions = 0
        for _ = 1, 30 do
            sim:advance(6000)
            if result(sim).finished then break end
            questions = questions + 1
            p:press(questions == 2 and NO or YES)
        end
        r = result(sim)
        expect(r.finished):is(true)
        expect(questions):is(13) -- a loose texture has nothing to look at
        expect(failed(r.steps)):count(1)
        expect(failed(r.steps)[1]):matches('person: ')
    end)

    it('leaves nothing behind and brings the player back', function()
        local sim = world()
        local p = tester(sim, { name = 'Ann', coords = vector3(10.0, 20.0, 30.0) })
        measured(sim)
        pictured(sim)
        sim:advance(6000)
        p:press(STOP)
        sim:advance(3000)
        expect(result(sim).finished):is(true)
        expect(#sim:entities('vehicle') + #sim:entities('object')):is(0)
        expect(#(p:coords() - vector3(10.0, 20.0, 30.0))):below(3.0)
    end)

    it('knows which asset was loading when the game crashed', function()
        local sim = world({ HasAnimDictLoaded = false })
        local p = tester(sim, 'Ann')
        sim:waitFor(function() return #sim:log('PROBE|anim|my@dict|begin') > 0 end, 100000)
        sim:advance(500)
        p:drop('Game crashed: gta-core-five.dll')
        sim:advance(100)
        local r = result(sim)
        expect(r.during.name):is('my@dict')
        expect(r.reason):has('crashed')
        expect(#r.steps):above(0) -- what was measured before it is kept

        -- The second try leaves it out and gets to the end.
        walked = nil
        tester(sim, 'Ann')
        measured(sim)
        local lost = failed(result(sim).steps)
        expect(lost):count(1)
        expect(lost[1]):is('anim: the game went away Game crashed: gta-core-five.dll')
    end)

    it('keeps one picture of every asset, from the tester only', function()
        local sim = world()
        tester(sim, 'Ann')
        local bob = sim:join('Bob')
        measured(sim)
        pictured(sim)
        local pictures = result(sim).pictures
        expect(#pictures):is(12) -- all but the texture and the sound
        expect(sim:file(RESOURCE, pictures[1].file):sub(1, 3)):is('\xff\xd8\xff')
        bob:emit('forge-probe:picture', 1, '/9j/AAAA')
        sim:advance(200)
        expect(#sim:file(RESOURCE, pictures[1].file)):is(10)
    end)

    it('listens to the first player only', function()
        local sim = world()
        tester(sim, 'Ann')
        local bob = sim:join('Bob')
        measured(sim)
        local before = #result(sim).steps
        bob:emit('forge-probe:steps', { { kind = 'car', name = 'x', step = 'y', ok = false } })
        bob:emit('forge-probe:phase', 'finished', 'gta5', 1)
        sim:advance(200)
        expect(#result(sim).steps):is(before)
        expect(result(sim).finished):is(false)
        expect(bob:received('forge-probe:go')):count(0)
    end)

    it('does nothing on a large server', function()
        local sim = Sim.new({ setup = good, convars = { sv_maxClients = '48' } })
        local p = tester(sim, 'Ann')
        sim:advance(20000)
        expect(p:received('forge-probe:go')):count(0)
        expect(sim:log('only works up to 10')):count(1)
        expect(sim:log('PROBE|')):count(0)
        expect(sim:unhandled('forge%-probe:ready')):count(1) -- the server part has stopped itself
    end)
end)

it('runs by itself without a server', function()
    local sim = world({ GetCurrentServerEndpoint = function() return nil end })
    local p = tester(sim, 'Ann')
    sim:waitFor(function() return #sim:log('measured|ok') > 0 end, 200000)
    expect(p:sent('forge-probe:ready')):count(0)
    expect(sim:file(RESOURCE, 'result.json')).never:exists()
end)

describe('one thing wrong', function()
    -- what the game answers, and the step that has to notice it
    local FAULTS = {
        { 'car', 'IsModelInCdimage', false, 'model known' },
        { 'car', 'GetVehicleHandlingFloat', 1800.0, 'handling' },
        { 'car', 'GetLabelText', 'NULL', 'has a name' },
        { 'car', 'GetNumVehicleMods', 0, 'tuning parts' },
        { 'car', 'SetVehicleForwardSpeed', function() end, 'rolls' },
        { 'prop', 'HasModelLoaded', false, 'model loaded' },
        { 'prop', 'GetShapeTestResult', function() return 2, false, vector3(0.0, 0.0, 0.0), vector3(0.0, 0.0, 0.0), 0 end, 'is solid' },
        { 'prop', 'SetEntityVelocity', function() end, 'moves when it is pushed' },
        { 'interior', 'GetInteriorFromEntity', 0, 'is inside' },
        { 'interior', 'TaskGoStraightToCoord', function() end, 'walked through' },
        { 'radio', 'GetPlayerRadioStationName', 'OFF', 'the station plays' },
        { 'page', 'SendNuiMessage', function() end, 'the page answers' },
        { 'placed', 'HasModelLoaded', false, 'the map loads it' },
        { 'interior', 'GetInteriorAtCoords', 0, 'interior exists' },
        { 'interior', 'GetInteriorPortalCount', 0, 'portals' },
        { 'interior', 'GetRoomKeyFromEntity', 0, 'player is in the room' },
        { 'clothing', 'GetNumberOfPedCollectionDrawableVariations', 0, 'pieces' },
        { 'clothing', 'HaveAllStreamingRequestsCompleted', false, 'piece 0' },
        { 'weapon', 'IsWeaponValid', false, 'weapon known' },
        { 'weapon', 'GetWeaponDamage', 26.0, 'damage' },
        { 'weapon', 'DoesWeaponTakeWeaponComponent', false, 'takes COMPONENT_X' },
        { 'sound', 'RequestScriptAudioBank', false, 'bank loaded' },
        { 'sound', 'HasSoundFinished', 1, 'plays' },
        { 'anim', 'DoesAnimDictExist', false, 'dictionary known' },
        { 'anim', 'GetAnimDuration', 0.0, 'clip wave' },
        { 'effect', 'StartParticleFxLoopedAtCoord', 0, 'spark burns' },
        { 'texture', 'GetTextureResolution', function() return vector3(4.0, 4.0, 0.0) end, 'picture sign' },
        { 'ped', 'IsModelAPed', false, 'is a ped' },
        { 'tattoo', 'HasStreamedTextureDictLoaded', false, 'picture loaded' },
    }

    it('is seen by the step that names it', function()
        local sim = world({ GetCurrentServerEndpoint = function() return nil end })
        local p = tester(sim, 'Ann')
        sim:waitFor(function() return #sim:log('|measured|') > 0 end, 200000)
        sim:advance(6000)
        p:press(STOP)
        sim:advance(1000)
        for _, fault in ipairs(FAULTS) do
            local kind, native, value, step = table.unpack(fault)
            good(sim)
            sim:mock(native, value)
            p:eval(RESOURCE, ([[
                Answer = nil
                CreateThread(function()
                    for _, entry in ipairs(ForgeProbeList) do
                        if entry.kind == '%s' then Answer = ForgeProbe.run(entry) break end
                    end
                end)]]):format(kind))
            sim:waitFor(function() return p:eval(RESOURCE, 'return Answer ~= nil') end, 60000)
            local found = failed(p:eval(RESOURCE, 'return Answer'))
            expect(found[1], kind .. ' ' .. native):exists()
            expect(found[1], kind .. ' ' .. native):has(('%s: %s'):format(kind, step))
        end
    end)
end)

-- Round trips through the real development resource, with only game natives replaced.
local function fixture()
    local sim = Sim.new { resources = { 'forge-live' }, convars = { sv_maxClients = '8', sv_master1 = '' }, players = 1 }
    local objects, seq, tap = {}, 0, nil
    for _, name in ipairs({ 'IsModelInCdimage', 'IsModelValid', 'HasModelLoaded' }) do sim:mock(name, true, 'client') end
    for _, name in ipairs({ 'IsModelAPed', 'IsModelAVehicle', 'NetworkGetEntityIsNetworked', 'IsPauseMenuActive', 'IsNuiFocused' }) do
        sim:mock(name, false, 'client')
    end
    sim:mock('CreateObjectNoOffset', function(hash, x, y, z, network)
        assert(not network)
        seq = seq + 1
        objects[seq] = hash
        return seq
    end, 'client')
    sim:mock('GetEntityModel', function(h) return objects[h] end, 'client')
    sim:mock('DoesEntityExist', function(h) return objects[h] ~= nil end, 'client')
    sim:mock('DeleteEntity', function(h) assert(objects[h]); objects[h] = nil end, 'client')
    sim:mock('IsDisabledControlJustPressed', function(_, key)
        if tap == key then tap = nil; return true end
        return false
    end, 'client')
    sim:mock('IsDisabledControlPressed', false, 'client')
    local function post(mode, args, op)
        args = args or {}
        args.mode = mode
        local response = sim:request('forge-live', {
            path = '/' .. (op or 'place'), method = 'POST', headers = { ['X-Forge-Token'] = ('ab12'):rep(16) },
            body = json.encode(args)
        })
        assert(response.status == 200, response.body)
        return response.json
    end
    return sim, post, objects, function(key) tap = key; sim:wait(300) end
end

local function cone()
    return { kind = 'prop', model = 'prop_roadcone02a', at = { 1, 2, 3 }, rot = { 0, 0, 90 } }
end

describe('live place', function()
    it('routes every preview operation to the selected client', function()
        local _, post = fixture()
        for _, op in ipairs({ 'attach', 'ped' }) do expect(post('clear', { clear = true }, op).ok):is(true) end
        expect(post('list', { player = 99 }).error):has('no player')
    end)

    it('rejects malformed player, oversized payload and load count before forwarding', function()
        local _, post = fixture()
        expect(post('list', { player = 1.5 }).error):has('player ID')
        expect(post('list', { padding = ('a'):rep(16385) }).error):has('16 KiB')
        local items = {}
        for i = 1, 201 do items[i] = {} end
        expect(post('load', { items = items }).error):has('1 to 200')
    end)

    it('nudges, edits, undoes, confirms, replays and removes local props', function()
        local sim, post, objects, tap = fixture()
        expect(post('start', cone()).result.preview):equals(cone())
        expect(post('start', cone()).ok):is(false)
        tap(175)
        expect(post('status').result.preview.at):equals({ 1.1, 2, 3 })
        expect(post('undo').result.preview):equals(cone())
        expect(post('set', { rot = { -12, 3, 30 } }).result.preview.rot):equals({ -12, 3, 30 })
        expect(post('undo').result.preview):equals(cone())
        expect(post('confirm').result.items):equals({ cone() })
        expect(post('load', { items = { cone() } }).ok):is(false)
        expect(post('remove').ok):is(true)
        expect(next(objects)):is(nil)
        expect(#post('load', { items = { cone(), cone() } }).result.items):is(2)
        sim:restart('forge-live')
        expect(next(objects)):is(nil)
    end)

    it('aims, snaps to a surface, undoes and accepts keyboard input', function()
        local sim, post, objects, tap = fixture()
        sim:mock('GetGameplayCamCoord', vector3(10.0, 20.0, 30.0), 'client')
        sim:mock('GetGameplayCamRot', vector3(0.0, 0.0, 0.0), 'client')
        sim:mock('StartExpensiveSynchronousShapeTestLosProbe', 7, 'client')
        sim:mock('GetShapeTestResult', function() return 2, 1, vector3(10.0, 25.0, 30.0), vector3(0.0, -1.0, 0.0), 0 end, 'client')
        sim:mock('GetInteriorAtCoords', 0, 'client')
        sim:mock('GetRoomKeyFromEntity', 0, 'client')
        sim:mock('GetNameOfZone', 'DOWNT', 'client')
        sim:mock('GetStreetNameAtCoord', 0, 'client')
        sim:mock('GetStreetNameFromHashKey', 'Test St', 'client')
        expect(post('start', { model = cone().model }).result.preview.at):equals({ 10, 25, 30 })
        sim:mock('PlaceObjectOnGroundProperly', false, 'client')
        expect(post('snap').ok):is(false)
        sim:mock('PlaceObjectOnGroundProperly', true, 'client')
        sim:mock('GetEntityCoords', vector3(10.0, 25.0, 28.0), 'client')
        sim:mock('GetEntityRotation', vector3(0.0, 0.0, 5.0), 'client')
        expect(post('snap').result.preview.at):equals({ 10, 25, 28 })
        tap(48)
        tap(37)
        tap(44)
        tap(191)
        local item = post('list').result.items[1]
        expect(item.at):equals({ 10, 25, 30 })
        expect(item.rot):equals({ 0, 0, 15 })
        post('clear')
        expect(next(objects)):is(nil)
    end)

    it('edits by row, with the last confirmed coordinates kept until confirmation', function()
        local _, post = fixture()
        post('load', { items = { cone(), cone() } })
        expect(post('edit', { index = 3 }).ok):is(false)
        expect(post('edit', { index = 2 }).result.editing):is(2)
        expect(post('set', { at = { 4, 5, 6 } }).result.items[2]):equals(cone())
        expect(post('remove').ok):is(false)
        expect(post('cancel').result.items[2]):equals(cone())
        post('edit', { index = 1 })
        post('set', { at = { 4, 5, 6 } })
        local rows = post('confirm').result.items
        expect(rows[1].at):equals({ 4, 5, 6 })
        expect(rows[2]):equals(cone())
    end)

    it('cleans up an idle preview and keeps what is confirmed', function()
        local sim, post, objects = fixture()
        local time = 0
        sim:mock('GetGameTimer', function() return time end, 'client')
        post('start', cone())
        post('confirm')
        post('start', cone())
        time = 300001
        sim:advance(300)
        expect(objects[2]):is(nil)
        expect(#post('list').result.items):is(1)
        time = 1800001
        sim:advance(300)
        expect(#post('list').result.items):is(1)
    end)

    it('rolls back failed loads, rejects bad numbers and forgets cancelled previews', function()
        local sim, post, objects = fixture()
        expect(post('load', { items = { cone(), {} } }).ok):is(false)
        expect(next(objects)):is(nil)
        expect(post('start', cone()).ok):is(true)
        expect(post('set', { at = { 1, 2, 50001 } }).ok):is(false)
        expect(post('set', { rot = { 1, 2, '3' } }).ok):is(false)
        expect(post('cancel').ok):is(true)
        expect(next(objects)):is(nil)
        sim:mock('IsModelAVehicle', true, 'client')
        expect(post('start', cone()).ok):is(false)
        expect(next(objects)):is(nil)
    end)

    it('places peds and vehicles on the ground, and zones, balls and spots without a model', function()
        local sim, post, objects = fixture()
        local made = {}
        for _, name in ipairs({ 'CreatePed', 'CreateVehicle' }) do
            sim:mock(name, function(...)
                local hash = name == 'CreatePed' and select(2, ...) or (...)
                made[#made + 1] = name
                objects[100 + #made] = hash
                return 100 + #made
            end, 'client')
        end
        sim:mock('IsModelAPed', function(h) return h == joaat('a_m_y_hipster_01') end, 'client')
        sim:mock('IsModelAVehicle', function(h) return h == joaat('adder') end, 'client')
        expect(post('start', { model = 'a_m_y_hipster_01', at = { 1, 2, 3 }, rot = { 10, 10, 90 } }).result.preview):equals(
            { kind = 'ped', model = 'a_m_y_hipster_01', at = { 1, 2, 3 }, rot = { 0, 0, 90 } })
        post('confirm')
        expect(post('start', { model = 'adder', at = { 1, 2, 3 } }).result.preview.kind):is('vehicle')
        post('confirm')
        expect(made):equals({ 'CreatePed', 'CreateVehicle' })
        expect(post('start', { kind = 'zone', name = 'till', at = { 1, 2, 3 }, size = { 2, 2, 2 } }).result.preview.name):is('till')
        expect(post('set', { size = { 4, 1, 2 } }).result.preview.size):equals({ 4, 1, 2 })
        post('confirm')
        expect(post('start', { kind = 'sphere', at = { 1, 2, 3 }, size = { 1.5 } }).ok):is(true)
        post('confirm')
        expect(post('start', { kind = 'spot', at = { 1, 2, 3 } }).ok):is(true)
        expect(#post('confirm').result.items):is(5)
        for _, bad in ipairs({ { kind = 'zone', at = { 1, 2, 3 } }, { kind = 'house', at = { 1, 2, 3 } }, { kind = 'spot', at = { 1, 2, 3 }, name = "x' }" },
            { kind = 'ped', model = 'adder', at = { 1, 2, 3 } } }) do
            expect(post('start', bad).ok):is(false)
        end
        post('clear')
        expect(next(objects)):is(nil)
    end)

    it('turns angles into the axes of the gizmo and back', function()
        local sim = fixture()
        local worst = sim.players[1]:eval('forge-live', [[
            local worst = 0
            for x = -80, 80, 20 do for y = -170, 170, 34 do for z = -170, 170, 34 do
                local back = Live.angles(Live.axes({ x, y, z }))
                for i, v in ipairs({ x, y, z }) do worst = math.max(worst, math.abs((back[i] - v + 180) % 360 - 180)) end
            end end end
            local _, f = Live.axes({ 0, 0, 90 })
            assert(math.abs(f[1] + 1) < 0.0001, 'a heading of 90 looks west')
            return worst
        ]], 1)
        expect(worst < 0.001):is(true)
    end)

    it('moves with the mouse as one step back, and gives the mouse free on every way out', function()
        local sim, post, _, tap = fixture()
        local cursor = 0
        sim:mock('EnterCursorMode', function() cursor = cursor + 1 end, 'client')
        sim:mock('LeaveCursorMode', function() cursor = cursor - 1 end, 'client')
        for _, out in ipairs({ 'cancel', 'confirm', 'clear', 'stop' }) do
            post('start', cone())
            tap(23)
            expect(cursor):is(1)
            -- a mock gets a copy of the buffer, the game writes into it: so the function itself is replaced
            sim.players[1]:eval('forge-live', [[
                local moves = 3
                DrawGizmo = function(buffer)
                    if moves == 0 then return false end
                    moves = moves - 1
                    local x = (buffer:blob_unpack(49, '<f'))
                    buffer:blob_pack(49, '<f', x + 1.0)
                    return true
                end
            ]])
            sim:wait(300)
            expect(post('status').result.preview.at):equals({ 4, 2, 3 })
            expect(post('status').result.preview.rot):equals({ 0, 0, 90 })
            expect(post('undo').result.preview.at):equals({ 1, 2, 3 })
            expect(post('redo').result.preview.at):equals({ 4, 2, 3 })
            if out == 'stop' then sim:restart('forge-live') else post(out) end
            expect(cursor):is(0)
        end
    end)

    it('goes on while a key is held, along the axes the camera shows', function()
        local sim, post, _, tap = fixture()
        sim:mock('GetGameplayCamRot', vector3(0.0, 0.0, 88.0), 'client')
        post('start', cone())
        tap(172)
        expect(post('status').result.preview.at):equals({ 0.9, 2, 3 })
        sim:mock('IsDisabledControlPressed', function(_, k) return k == 172 end, 'client')
        tap(172)
        sim:wait(600)
        expect(post('status').result.preview.at[1] < 0.5):is(true)
    end)

    it('keeps the list through a restart, and the one before it', function()
        local sim, post = fixture()
        post('load', { items = { cone(), cone() }, last = true })
        sim:wait(100)
        expect(#post('x', {}, 'placed').result.items):is(2)
        sim:restart('forge-live')
        expect(#post('list').result.items):is(0)
        sim.players[1]:command('forge resume')
        sim:wait(300)
        expect(#post('list').result.items):is(2)
        sim:restart('forge-live')
        post('start', cone())
        post('confirm')
        sim:wait(100)
        expect(#post('x', {}, 'placed').result.items):is(1)
        expect(#json.decode(sim:eval('forge-live', [[
            for _, d in ipairs({ GetPlayerIdentifierByType(1, 'license') or GetPlayerName(1) }) do
                return LoadResourceFile('forge-live', ('placed-%08x.before.json'):format(joaat(d) & 0xffffffff))
            end
        ]])).items):is(2)
    end)

    it('sends an event as the player, with the values nobody expects', function()
        local sim, post = fixture()
        sim:eval('forge-live', [[
            RegisterNetEvent('shop:buy', function(a, b, c) print(('%s got %s %s %s'):format(source, a, b == nil, c ~= c)) end)
        ]])
        local r = post('x', { name = 'shop:buy', calls = { { n = 3, ['1'] = 'bread', ['3'] = { ['$'] = 'nan' } } } }, 'event')
        expect(r.result.sent):is(1)
        expect(table.concat(r.result.lines)):has('1 got bread true true')
        expect(post('x', { name = 'forge-live:placed', calls = { { n = 0 } } }, 'event').ok):is(false)
    end)

    it('looks at things, copies them, places the same again and hides one, by keys alone', function()
        local sim, post, objects, tap = fixture()
        local me = sim.players[1]
        objects[77] = joaat('prop_bin_01a')
        sim:mock('StartExpensiveSynchronousShapeTestLosProbe', 7, 'client')
        sim:mock('GetShapeTestResult', function() return 2, 1, vector3(10.0, 25.0, 30.0), vector3(0.0, -1.0, 0.0), 77 end, 'client')
        sim:mock('GetEntityType', 3, 'client')
        sim:mock('GetEntityArchetypeName', 'prop_bin_01a', 'client')
        sim:mock('GetEntityCoords', vector3(10.0, 25.0, 29.5), 'client')
        sim:mock('GetEntityHeading', 90.0, 'client')
        sim:mock('GetModelDimensions', function() return vector3(-1.0, -1.0, 0.0), vector3(1.0, 1.0, 2.0) end, 'client')
        local hidden = {}
        sim:mock('CreateModelHide', function(_, _, _, _, model) hidden[model] = true end, 'client')
        sim:mock('RemoveModelHide', function(_, _, _, _, model) hidden[model] = nil end, 'client')
        local function copied()
            local all = me:nuiMessages()
            return all[#all] and all[#all].copy
        end
        me:command('forge')
        sim:wait(300)
        tap(157)
        expect(copied()):is('vector3(10.0000, 25.0000, 30.0000)')
        tap(158)
        expect(copied()):is('vector4(10.0000, 25.0000, 29.5000, 90.00)')
        tap(160)
        expect(copied()):is('prop_bin_01a')
        tap(164)
        expect(json.decode(copied()).entity.name):is('prop_bin_01a')
        tap(178)
        expect(hidden[joaat('prop_bin_01a')]):is(true)
        expect(post('list').result.items[1].kind):is('hide')
        me:command('forge remove 1')
        sim:wait(100)
        expect(next(hidden)):is(nil)
        tap(165)
        expect(post('status').result.preview):equals({ kind = 'prop', model = 'prop_bin_01a', at = { 10, 25, 29.5 }, rot = { 0, 0, 90 } })
        tap(26)
        expect(copied()):is("{ model = 'prop_bin_01a', coords = vector3(10.0, 25.0, 29.5), rotation = vector3(0.0, 0.0, 90.0) }")
        tap(191)
        expect(#post('list').result.items):is(1)
        me:command('forge zone till')
        sim:wait(300)
        expect(post('status').result.preview.name):is('till')
        tap(45)
        tap(45)
        tap(10)
        expect(post('status').result.preview.size):equals({ 2, 2, 2.1 })
        expect(#sim:errors()):is(0)
    end)
end)

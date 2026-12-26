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
    return { model = 'prop_roadcone02a', at = { 1, 2, 3 }, rot = { 0, 0, 90 } }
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
        for i = 1, 33 do items[i] = cone() end
        expect(post('load', { items = items }).error):has('1 to 32')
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

    it('cleans up idle previews and expires saved objects separately', function()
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
        expect(next(objects)):is(nil)
        expect(#post('list').result.items):is(0)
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
end)

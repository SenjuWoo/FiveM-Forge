local sim, player, tuned, linked, switched

before_each(function()
    sim = Sim.new()
    tuned, linked, switched = sim:watch('SetEmitterRadioStation'), sim:watch('LinkStaticEmitterToEntity'), sim:watch('SetStaticEmitterEnabled')
    player = sim:join('Guest')
    player:setCoords(3000.0, 3000.0, 30.0)
end)

local HERE = vector3(500.0, 500.0, 30.0)

local function visit(p, coords)
    p:setCoords(coords.x, coords.y, coords.z)
    sim:advance(3000)
end

describe('{{name}}', function()
    it('plays at a place for whoever comes near, and is silent elsewhere', function()
        local id = sim:export('{{name}}', 'play', 'RADIO_07_DANCE_01', HERE)
        sim:advance(1500)
        expect(#linked):is(0)
        visit(player, HERE + vector3(10.0, 0.0, 0.0))
        expect(#linked):is(1)
        expect(tuned[#tuned].args[2]):is('RADIO_07_DANCE_01')
        sim:export('{{name}}', 'tune', id, 'RADIO_01_CLASS_ROCK')
        sim:advance(1500)
        expect(tuned[#tuned].args[2]):is('RADIO_01_CLASS_ROCK')
        expect(sim:export('{{name}}', 'stop', id)):is(true)
        sim:advance(1500)
        expect(switched[#switched].args[2]):is(false)
    end)

    it('takes the nearest of two speakers', function()
        sim:export('{{name}}', 'play', 'RADIO_07_DANCE_01', HERE)
        sim:export('{{name}}', 'play', 'RADIO_02_POP', HERE + vector3(40.0, 0.0, 0.0))
        visit(player, HERE)
        expect(tuned[#tuned].args[2]):is('RADIO_07_DANCE_01')
        visit(player, HERE + vector3(40.0, 0.0, 0.0))
        expect(tuned[#tuned].args[2]):is('RADIO_02_POP')
    end)

    it('refuses what is no station', function()
        sim:export('{{name}}', 'play', 'http://example.com/a.mp3', HERE)
        expect(#sim:errors('is no station')):is(1)
        sim:export('{{name}}', 'tune', 's1', "RADIO_'; DROP")
        expect(#sim:errors('is no station')):is(2)
    end)
--@if place=club

    it('lets only the DJ at the desk change the station', function()
        local place = sim:eval('{{name}}', 'Config.places[1]')
        local function station() return sim:eval('{{name}}', "GlobalState['{{name}}:speakers'].s1.station") end
        local before = station()
        player:emit('{{name}}:next', 's1')
        expect(station()):is(before)
        visit(player, place.dj)
        player:emit('{{name}}:next', 's1')
        expect(station()):is(before)
        sim:mock('IsPlayerAceAllowed', true)
        sim:advance(3000)
        player:emit('{{name}}:next', { 's1' })
        expect(station()):is(before)
        player:emit('{{name}}:next', 's1')
        sim:advance(100)
        expect(station() ~= before):is(true)
    end)
--@end
--@if place=box

    it('puts a music box down, changes its station and picks it up', function()
        local function boxes()
            local n, station = 0, nil
            for _, s in pairs(sim:eval('{{name}}', "GlobalState['{{name}}:speakers']") or {}) do n, station = n + 1, s.station end
            return n, station
        end
        visit(player, HERE)
        player:command('musicbox')
        sim:advance(3000)
        local n, first = boxes()
        expect(n):is(1)
        player:command('musicbox next')
        sim:advance(3000)
        expect(select(2, boxes()) ~= first):is(true)
        visit(player, HERE + vector3(100.0, 0.0, 0.0))
        player:command('musicbox') -- one for each player
        sim:advance(3000)
        expect((boxes())):is(1)
        visit(player, HERE)
        player:command('musicbox')
        sim:advance(1000)
        expect((boxes())):is(0)
    end)
--@end
end)

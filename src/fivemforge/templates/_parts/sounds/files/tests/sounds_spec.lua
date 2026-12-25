local sim, near, far
local one, loop -- a one-shot and a loop, when the resource has them

before_each(function()
    sim = Sim.new()
    sim:mock('HasSoundFinished', false, 'client')
    near, far = sim:join('Near'), sim:join('Far')
    near:setCoords(100.0, 100.0, 30.0)
    far:setCoords(3000.0, 3000.0, 30.0)
    for name, sound in pairs(sim:eval('{{name}}', 'Sounds')) do
        if sound.loop then loop = loop or name else one = one or name end
    end
end)

describe('{{name}}', function()
    it('plays a sound only for players in range', function()
        if not one then return end
        local played = sim:watch('PlaySoundFromCoord')
        expect(sim:export('{{name}}', 'playAt', one, vector3(101.0, 100.0, 30.0))):is(1)
        sim:advance(500)
        expect(#played):is(1)
        expect(#near:received('{{name}}:play')):is(1)
        expect(#far:received('{{name}}:play')):is(0)
    end)

    it('releases the sound and later the bank', function()
        if not one then return end
        local ids, banks = sim:watch('ReleaseSoundId'), sim:watch('ReleaseNamedScriptAudioBank')
        sim:export('{{name}}', 'playFor', one, near.id)
        sim:advance(1000)
        expect(#ids):is(0)
        sim:mock('HasSoundFinished', true, 'client')
        sim:advance(1000)
        expect(#ids):is(1)
        expect(#banks):is(0)
        sim:advance(35000)
        expect(#banks):is(1)
    end)

    it('starts and stops a loop with the distance, also for players who come later', function()
        if not loop then return end
        local started, stopped = sim:watch('PlaySoundFromCoord'), sim:watch('StopSound')
        local id = sim:export('{{name}}', 'loopAt', loop, vector3(100.0, 100.0, 30.0))
        sim:advance(1500)
        expect(#started):is(1)
        near:setCoords(2000.0, 100.0, 30.0)
        sim:advance(1500)
        expect(#stopped):is(1)
        far:setCoords(100.0, 100.0, 30.0)
        sim:advance(1500)
        expect(#started):is(2)
        expect(sim:export('{{name}}', 'stop', id)):is(true)
        sim:advance(1500)
        expect(#stopped):is(2)
    end)

    it('ends a loop with the entity it hangs on', function()
        if not loop then return end
        local net = sim:spawn('vehicle', 'sultan', vector3(105.0, 100.0, 30.0)).net
        local car = sim:eval('{{name}}', 'NetworkGetEntityFromNetworkId(...)', net)
        sim:export('{{name}}', 'loopOn', loop, car)
        sim:advance(1500)
        expect(sim:global('{{name}}:loops')):exists()
        sim:eval('{{name}}', 'DeleteEntity(...)', car)
        sim:advance(1500)
        expect(sim:global('{{name}}:loops')):is(nil)
    end)

    it('refuses names it does not have', function()
        sim:export('{{name}}', 'playAt', 'nothing_like_this', vector3(0.0, 0.0, 0.0))
        expect(#sim:errors('there is no sound')):is(1)
        expect(#near:received('{{name}}:play')):is(0)
    end)

    it('is silent after a stop', function()
        if one then sim:export('{{name}}', 'playFor', one, near.id) end
        if loop then sim:export('{{name}}', 'loopAt', loop, vector3(100.0, 100.0, 30.0)) end
        sim:advance(1500)
        local stopped = sim:watch('StopSound')
        sim:stop('{{name}}')
        expect(#stopped):above(0)
        expect(sim:global('{{name}}:loops')):is(nil)
    end)
end)

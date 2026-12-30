local RESOURCE = '{{name}}'
local PLACE = vector3(200.0, 200.0, 30.0) -- far from every speaker of the config
local sim, player, vehicle

---What the page of a player plays now, by id. Ids of vehicles are handles, which differ from client to client.
---@return table<string, table>
local function mix(who)
    local messages = (who or player):nuiMessages('mix')
    local sounds = {}
    for _, sound in ipairs(#messages > 0 and messages[#messages].data.list or {}) do
        sounds[sound.id:match('^vehicle') or sound.id] = sound
    end
    return sounds
end

local function vehicleSound(who) return mix(who).vehicle end

before_each(function()
    sim = Sim.new()
    player = sim:join('Ann'):login()
    player:setCoords(PLACE)
    vehicle = sim:spawn('vehicle', 'sultan', PLACE)
    player:enter(vehicle, -1)
--@if wheel!=
    local set = sim:watch('SetVehRadioStation') -- the wheel stands where a script put it last
    player:mock('GetPlayerRadioStationName', function() return set[#set] and set[#set].args[2] end)
--@end
    sim:advance(1500)
end)

describe('a vehicle', function()
    it('plays the next station with each press and ends with off', function()
        local count = sim:eval(RESOURCE, '#Config.Stations')
        for index = 1, count do
            player:command('{{ident}}_next')
            sim:advance(600)
            expect(vehicleSound().url):has(sim:eval(RESOURCE, 'Config.Stations[...].url or Config.Stations[...].file', index))
            expect(vehicleSound().pan):is(0)
        end
        player:command('{{ident}}_next')
        sim:advance(600)
        expect(vehicleSound()):is(nil)
        expect(#player:notifications()):is(count + 1)
    end)

    it('is quieter outside, comes from its side, and ends out of reach', function()
        player:command('{{ident}}_next')
        sim:advance(600)
        local inside = vehicleSound().gain

        local other = sim:join('Ben'):login()
        other:mock('GetGameplayCamRot', vector3(0.0, 0.0, 0.0)) -- looks north, so east is right
        other:setCoords(PLACE - vector3(8.0, 0.0, 0.0))
        sim:advance(1500)
        expect(vehicleSound(other).gain):below(inside)
        expect(vehicleSound(other).pan):above(0.5)
        expect(vehicleSound(other).dull):is(true)
        expect(vehicleSound().dull):is(false)
        expect(vehicleSound(other).since):is(vehicleSound().since)

        other:setCoords(PLACE - vector3(100.0, 0.0, 0.0))
        sim:advance(1500)
        expect(vehicleSound(other)):is(nil)
    end)

    it('obeys only its driver, and only with a station that exists', function()
        local passenger = sim:join('Ben'):login()
        passenger:enter(vehicle, 0)
        passenger:emit(RESOURCE .. ':station', 'tape')
        for _, junk in ipairs({ 'nothing', 5, true, {} }) do player:emit(RESOURCE .. ':station', junk) end
        sim:advance(600)
        expect(sim:eval(RESOURCE, 'Entity(NetworkGetEntityFromNetworkId(...)).state["{{ident}}"]', vehicle.net)):is(nil)
        expect(sim:errors()):count(0)
    end)

    it('ignores a state another client made up', function()
        for _, junk in ipairs({ 'tape', { station = 'https://example.com/a.mp3', since = 1 }, { station = 'tape', since = 'now' } }) do
            sim:eval(RESOURCE, 'Entity(NetworkGetEntityFromNetworkId((...))).state:set("{{ident}}", select(2, ...), true)', vehicle.net, junk)
            sim:advance(600)
            expect(vehicleSound()):is(nil)
        end
        expect(sim:errors()):count(0)
    end)
end)

describe('a speaker', function()
    local name, speaker

    before_each(function()
        name = sim:eval(RESOURCE, 'next(Config.Speakers)')
        speaker = sim:eval(RESOURCE, 'Config.Speakers[...]', name)
        player:leave()
        player:setCoords(speaker.coords)
        sim:export(RESOURCE, 'setSpeaker', name, false)
        sim:advance(1500)
    end)

    it('follows the export and the command', function()
        expect(mix()['speaker:' .. name]):is(nil)
        expect(sim:export(RESOURCE, 'setSpeaker', name, 'tape')):is(true)
        sim:advance(1500)
        expect(mix()['speaker:' .. name].gain):is(speaker.volume)

        sim:console(('{{ident}} %s off'):format(name))
        sim:advance(1500)
        expect(mix()['speaker:' .. name]):is(nil)
        expect(sim:export(RESOURCE, 'setSpeaker', name, 'nothing')):is(false)
        expect(sim:export(RESOURCE, 'setSpeaker', 'nowhere', 'tape')):is(false)
    end)

    it('is dull behind walls and clear in the same room', function()
        player:mock('GetInteriorAtCoords', 7)
        player:mock('GetInteriorFromEntity', 0)
        sim:export(RESOURCE, 'setSpeaker', name, 'tape')
        sim:advance(1500)
        expect(mix()['speaker:' .. name].dull):is(true)

        player:mock('GetInteriorFromEntity', 7)
        sim:advance(1500)
        expect(mix()['speaker:' .. name].dull):is(false)
    end)

    it('takes the volume of the player into account and keeps it', function()
        sim:export(RESOURCE, 'setSpeaker', name, 'tape')
        player:command('{{ident}}_volume 50')
        sim:advance(1500)
        expect(mix()['speaker:' .. name].gain):is(speaker.volume / 2)
        expect(sim:kvp(RESOURCE, 'client' .. player.id)):exists()

        player:command('{{ident}}_volume 0')
        sim:advance(1500)
        expect(mix()['speaker:' .. name]):is(nil)
    end)
end)

--@if wheel!=
it('follows the wheel of the game', function()
    local wheel = 'RADIO_02_POP'
    player:mock('GetPlayerRadioStationName', function() return wheel end)
    sim:advance(3000)
    expect(vehicleSound()):is(nil)
    wheel = '{{wheel}}'
    sim:advance(3000)
    expect(vehicleSound().url):has('tape.ogg')
    wheel = 'RADIO_01_CLASS_ROCK'
    sim:advance(5000)
    expect(vehicleSound()):is(nil)
end)

--@end
it('leaves no radio on when it stops', function()
    player:command('{{ident}}_next')
    sim:advance(600)
    sim:stop(RESOURCE)
    expect(sim:global('{{ident}}')):is(nil)
    expect(vehicle.state and vehicle.state['{{ident}}']):is(nil)
end)

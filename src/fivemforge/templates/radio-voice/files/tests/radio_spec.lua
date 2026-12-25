-- The channels of the test, so your own config can change without breaking it.
local SHARED = [[

Config.Item, Config.Command, Config.StartRange = 'radio', 'radio', 2
Config.Ranges = { { name = 'Whisper', metres = 2.5 }, { name = 'Normal', metres = 8.0 }, { name = 'Shouting', metres = 20.0 } }
Config.Keys = { talk = 'LMENU', range = 'F11' }
]]
local SERVER = [[

Config.Channels = {
    [1] = { label = 'Police', jobs = { police = 0 } },
    [2] = { label = 'Command', jobs = { police = 2 } },
}
Config.Open = { first = 10, last = 20 }
]]

-- What pma-voice promises to other scripts, as its source has it. The voice itself is not in here.
local PMA = {
    server = [[
        local radio, checks = {}, {}
        local function setPlayerRadio(src, channel)
            if channel ~= 0 and checks[channel] and not checks[channel](src) then
                Player(src).state:set('radioChannel', 0, true)
                return TriggerClientEvent('pma-voice:radioChangeRejected', src)
            end
            radio[src] = channel ~= 0 and channel or nil
            Player(src).state:set('radioChannel', channel, true)
        end
        exports('setPlayerRadio', setPlayerRadio)
        exports('setPlayerCall', function(src, call) Player(src).state:set('callChannel', call, true) end)
        exports('addChannelCheck', function(channel, fn) checks[channel] = fn end)
        exports('getPlayersInRadioChannel', function(channel)
            local list = {}
            for src, own in pairs(radio) do if own == channel then list[src] = false end end
            return list
        end)
        RegisterNetEvent('pma-voice:setPlayerRadio', function(channel) setPlayerRadio(source, channel) end)
    ]],
    client = "exports('setRadioVolume', function(volume) Volume = volume end)",
}

local core = Sim.new():framework()
local OX <const> = core == 'ox' or core == 'own' -- grades start at 1 there, and the inventory finds a usable item by an export
local sim, chief, cadet, civilian

local function start(enhanced)
    sim = Sim.new({
        convars = { gamename = enhanced and 'gta5enhanced' or 'gta5' },
        stubs = not enhanced and { ['pma-voice'] = PMA } or nil,
        jobs = { police = { 'Cadet', 'Officer', 'Chief' } },
        items = { { name = 'radio', label = 'Radio', weight = 1, ox = OX and "server = { export = '{{name}}.use' }" or nil } },
        files = {
            ['{{name}}/config/shared.lua'] = function(text) return text .. SHARED end,
            ['{{name}}/config/server.lua'] = function(text) return text .. SERVER end,
        },
    })
    chief = sim:join('Chief'):login({ job = 'police', grade = OX and 3 or 2, duty = true, items = { radio = 1 } })
    cadet = sim:join('Cadet'):login({ job = 'police', grade = OX and 1 or 0, duty = true, items = { radio = 1 } })
    civilian = sim:join('Civilian'):login({ items = { radio = 1 } })
    sim:advance(1000)
end

local function tune(p, channel)
    sim:advance(1000)
    return (p:callback('{{name}}:tune', channel))
end

local function radioActive(p) return p:eval('{{name}}', 'return LocalPlayer.state.radioActive') end

local function channelOf(p)
    local channel = p:state('radioChannel')
    return channel ~= 0 and channel or nil
end

for _, enhanced in ipairs({ false, true }) do
    describe(enhanced and 'on Enhanced' or 'on Legacy with pma-voice', function()
        before_each(function() start(enhanced) end)

        it('lets a job into its channels from the right grade on, and everybody into the open ones', function()
            expect(tune(cadet, 1)):is(true)
            expect(channelOf(cadet)):is(1)
            expect(tune(cadet, 2)):is(false)
            expect(channelOf(cadet)):is(1)
            expect(tune(chief, 2)):is(true)
            expect(tune(civilian, 1)):is(false)
            expect(tune(civilian, 15)):is(true)
            expect(tune(civilian, 0)):is(true)
            expect(channelOf(civilian)):is(nil)

            for _, value in ipairs({ 21, 9, -1, 1.5, 0 / 0, 1e300, '15', {}, true }) do expect(tune(civilian, value)):is(false) end
            expect((civilian:callback('{{name}}:tune'))):is(false)
            expect(channelOf(civilian)):is(nil)
        end)

        it('needs the radio and switches off when it is gone', function()
            local poor = sim:join('Poor'):login()
            sim:advance(1000)
            expect(tune(poor, 15)):is(false)
            expect((poor:callback('{{name}}:open'))):is(nil)

            poor:give('radio')
            expect(tune(poor, 15)):is(true)
            sim:eval('{{name}}', 'Framework.hasItem = function() return false end')
            sim:advance(6000)
            expect(channelOf(poor)):is(nil)
            expect(poor:notices()):count(1)
        end)

        it('ends with the grade and the duty', function()
            tune(chief, 2)
            tune(cadet, 1)
            chief:setJob('police', OX and 1 or 0, true)
            sim:advance(200)
            expect(channelOf(chief)):is(nil)
            expect(channelOf(cadet)):is(1)
            cadet:setJob('police', OX and 1 or 0, false)
            sim:advance(200)
            expect(channelOf(cadet)):is(nil)
        end)

        it('opens with the item and with the command, and shows only what the player may use', function()
            cadet:use('radio')
            sim:advance(500)
            expect(cadet:menu().title):is('Radio')
            cadet:choose('Police')
            sim:advance(500)
            expect(channelOf(cadet)):is(1)

            cadet:command('radio')
            sim:advance(500)
            expect(cadet:menu().title):is('Radio, channel 1')
            local titles = {}
            for _, option in ipairs(cadet:menu().options) do titles[#titles + 1] = option.title end
            expect(titles).never:has('Command')
            cadet:choose('Switch off')
            sim:advance(500)
            expect(channelOf(cadet)):is(nil)

            civilian:command('radio')
            sim:advance(500)
            civilian:choose('Another channel')
            civilian:answer({ 12 })
            sim:advance(500)
            expect(channelOf(civilian)):is(12)
        end)

        it('connects calls for other scripts and mutes for staff only', function()
            for _, p in ipairs({ cadet, civilian }) do expect(sim:export('{{name}}', 'setCall', p.id, 700)):is(true) end
            expect(cadet:state('callChannel')):is(700)
            sim:export('{{name}}', 'setCall', cadet.id, 0)
            expect(cadet:state('callChannel')):is(0)

            civilian:command(('voicemute %d'):format(cadet.id))
            sim:warnings('voicemute')
            expect(sim:eval('{{name}}', 'return Voice.isMuted(...)', cadet.id)):is(false)
            chief:allow('command.voicemute')
            chief:command(('voicemute %d'):format(cadet.id))
            expect(sim:eval('{{name}}', 'return Voice.isMuted(...)', cadet.id)):is(true)
            chief:command(('voicemute %d'):format(cadet.id))
            expect(sim:eval('{{name}}', 'return Voice.isMuted(...)', cadet.id)):is(false)
            chief:command('voicemute 999')
            expect(chief:last('chat:addMessage').args[2]):is('voicemute <server id>')
        end)

        it('leaves nobody in a channel when it stops', function()
            tune(cadet, 1)
            sim:stop('{{name}}')
            sim:advance(500)
            expect(channelOf(cadet)):is(nil)
        end)
    end)
end

describe('pma-voice', function()
    before_each(function() start(false) end)

    it('asks this script when a client goes past it', function()
        civilian:emit('pma-voice:setPlayerRadio', 1)
        sim:advance(200)
        expect(channelOf(civilian)):is(nil)
        expect(civilian:received('pma-voice:radioChangeRejected')):count(1)
        cadet:emit('pma-voice:setPlayerRadio', 1)
        sim:advance(200)
        expect(channelOf(cadet)):is(1)
    end)

    it('keeps its checks after a restart of pma-voice', function()
        sim:restart('pma-voice')
        sim:advance(500)
        civilian:emit('pma-voice:setPlayerRadio', 1)
        sim:advance(200)
        expect(channelOf(civilian)):is(nil)
        expect(tune(cadet, 1)):is(true)
    end)

    it('says so when it is not there', function()
        sim:stop('pma-voice')
        expect(tune(cadet, 1)):is(false)
        sim:restart('{{name}}')
        expect(sim:log('pma%-voice is not running')):count(1)
    end)

    it('takes the volume of the radio', function()
        cadet:command('radio')
        sim:advance(500)
        cadet:choose('Volume')
        cadet:answer({ 60 })
        sim:advance(500)
        expect(cadet:eval('pma-voice', 'return Volume')):is(60)
    end)
end)

describe('native voice', function()
    before_each(function()
        start(true)
        chief:setCoords(0.0, 0.0, 70.0)
        cadet:setCoords(5.0, 0.0, 70.0)
        civilian:setCoords(15.0, 0.0, 70.0)
        sim:advance(1000)
    end)

    it('carries as far as the player chose', function()
        expect(cadet:hears(chief)):is(true)
        expect(civilian:hears(chief)):is(false)
        chief:key('F11')
        expect(chief:state('proximity').mode):is('Shouting')
        expect(civilian:hears(chief)):is(true)
        chief:key('F11')
        expect(chief:state('proximity')):equals({ index = 1, distance = 2.5, mode = 'Whisper' })
        expect(cadet:hears(chief)):is(false)

        sim:advance(2000)
        for _, value in ipairs({ 0, 4, 1.5, '3', {}, 500 }) do chief:emit('{{name}}:range', value) end
        sim:advance(500)
        expect(chief:state('proximity').index):is(1)
    end)

    it('keeps routing buckets apart and deletes what nobody uses', function()
        sim:eval('{{name}}', 'SetPlayerRoutingBucket(..., 7)', cadet.id)
        expect(cadet:hears(chief)):is(false)
        expect(sim:voiceChannels()):count(2)
        sim:eval('{{name}}', 'SetPlayerRoutingBucket(..., 0)', cadet.id)
        expect(cadet:hears(chief)):is(true)
        expect(sim:voiceChannels()):count(1)
    end)

    it('opens the radio while the key is down, with animation, click and HUD state', function()
        chief:setCoords(2000.0, 0.0, 70.0)
        tune(chief, 1)
        tune(cadet, 1)
        expect(cadet:hears(chief)):is(false)

        chief:command('+{{ident}}_talk')
        sim:advance(500)
        expect(cadet:hears(chief)):is(true)
        expect(civilian:hears(chief)):is(false)
        expect(radioActive(chief)):is(true)
        expect(chief:eval('{{name}}', "return IsEntityPlayingAnim(PlayerPedId(), 'random@arrests', 'generic_radio_enter', 3)")):truthy()
        expect(cadet:last('{{name}}:onAir')):is(chief.id)

        chief:command('-{{ident}}_talk')
        sim:advance(500)
        expect(cadet:hears(chief)):is(false)
        expect(radioActive(chief)):is(false)
        expect(chief:eval('{{name}}', "return IsEntityPlayingAnim(PlayerPedId(), 'random@arrests', 'generic_radio_enter', 3)")):falsy()
    end)

    it('does not open it for the dead, the muted, or without a channel, and always closes it', function()
        chief:setCoords(2000.0, 0.0, 70.0)
        chief:emit('{{name}}:talk', true)
        sim:advance(200)
        tune(chief, 1)
        tune(cadet, 1)
        expect(cadet:hears(chief)):is(false)

        chief:entity().health = 0
        chief:emit('{{name}}:talk', true)
        sim:advance(200)
        expect(cadet:hears(chief)):is(false)

        chief:entity().health = 200
        sim:export('{{name}}', 'setMuted', chief.id, true)
        chief:emit('{{name}}:talk', true)
        sim:advance(200)
        expect(cadet:hears(chief)):is(false)
        sim:export('{{name}}', 'setMuted', chief.id, false)
        expect(cadet:hears(chief)):is(true)

        chief:flood(50, '{{name}}:talk', true)
        chief:emit('{{name}}:talk', false)
        sim:advance(200)
        expect(cadet:hears(chief)):is(false)
    end)

    it('closes the radio when the speaker dies with the key down', function()
        tune(chief, 1)
        tune(cadet, 1)
        chief:command('+{{ident}}_talk')
        sim:advance(500)
        chief:entity().health = 0
        sim:advance(500)
        expect(radioActive(chief)):is(false)
    end)

    it('connects a call at any distance, and a mute stays when a channel changes', function()
        chief:setCoords(2000.0, 0.0, 70.0)
        for _, p in ipairs({ chief, cadet }) do sim:export('{{name}}', 'setCall', p.id, 700) end
        expect(cadet:hears(chief)):is(true)
        expect(civilian:hears(chief)):is(false)

        sim:export('{{name}}', 'setMuted', chief.id, true)
        sim:export('{{name}}', 'setCall', chief.id, 701)
        sim:export('{{name}}', 'setCall', cadet.id, 701)
        expect(cadet:hears(chief)):is(false)
        expect(chief:hears(cadet)):is(true)
    end)

    it('deletes every channel: when players leave and when it stops', function()
        tune(chief, 1)
        tune(cadet, 1)
        sim:export('{{name}}', 'setCall', chief.id, 700)
        expect(sim:voiceChannels()):count(3)
        chief:drop()
        sim:advance(200)
        expect(sim:voiceChannels()):count(2)
        sim:stop('{{name}}')
        expect(sim:voiceChannels()):count(0)
    end)
end)

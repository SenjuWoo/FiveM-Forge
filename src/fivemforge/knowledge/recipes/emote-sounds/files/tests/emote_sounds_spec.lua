describe('the sounds of animations', function()
    local sim, ann, ben
    local DICT <const>, CLIP <const> = 'cue@test', 'four_seconds'

    -- Stands in for the resource with the sounds: writes down what plays, when, and what is stopped.
    local BANK = [[
        Played, Stopped = {}, {}
        exports('play', function(sound) Played[#Played + 1] = { sound, GetGameTimer() } return #Played end)
        exports('stop', function(id) Stopped[#Stopped + 1] = id end)
    ]]

    before_each(function()
        sim = Sim.new({ stubs = { ['{{sounds}}'] = { client = BANK } } })
        sim:clip(DICT, CLIP, 4.0)
        ann, ben = sim:join('Ann'):login(), sim:join('Ben'):login()
        ann:setCoords(100.0, 100.0, 30.0)
        ben:setCoords(104.0, 100.0, 30.0)
        for _, player in ipairs({ ann, ben }) do
            player:eval('{{name}}', "Cues.add('cue@test', 'four_seconds', { { at = 0.25, name = 'clap' }, { at = 0.75, name = 'knock' } })")
        end
        sim:advance(500)
    end)

    local function play(player, flag, clip)
        player:eval('{{name}}', [[
            local clip, flag = ...
            CreateThread(function()
                RequestAnimDict('cue@test')
                while not HasAnimDictLoaded('cue@test') do Wait(0) end
                TaskPlayAnim(PlayerPedId(), 'cue@test', clip, 4.0, 4.0, -1, flag, 0.0, false, false, false)
            end)
        ]], clip or CLIP, flag)
    end

    ---@return string names in their order
    ---@return integer[] times
    local function heard(player)
        local names, times = {}, {}
        for i, one in ipairs(player:eval('{{sounds}}', 'return Played')) do names[i], times[i] = one[1], one[2] end
        return table.concat(names, ' '), times
    end

    it('come at their moments, on every screen near, once in every round', function()
        play(ann, 1)
        sim:advance(8300)
        for _, player in ipairs({ ann, ben }) do
            local names, times = heard(player)
            expect(names):is('clap knock clap knock')
            expect(times[2] - times[1]):near(2000, 100)
            expect(times[3] - times[1]):near(4000, 100)
        end
    end)

    it('come once when the clip stays in its last pose', function()
        play(ann, 2)
        sim:advance(12000)
        expect((heard(ben))):is('clap knock')
    end)

    it('end with the animation', function()
        play(ann, 1)
        sim:advance(2000)
        ann:eval('{{name}}', "StopAnimTask(PlayerPedId(), 'cue@test', 'four_seconds', 1.0)")
        sim:advance(6000)
        expect((heard(ann))):is('clap')
    end)

    it('are not heard far away, and somebody who arrives later hears only what is still to come', function()
        ben:setCoords(3000.0, 3000.0, 30.0)
        play(ann, 1)
        sim:advance(2200)
        expect((heard(ben))):is('')
        ben:setCoords(104.0, 100.0, 30.0)
        sim:advance(1500)
        expect((heard(ben))):is('knock')
    end)

    it('run as a loop for as long as the animation', function()
        for _, player in ipairs({ ann, ben }) do player:eval('{{name}}', "Cues.add('cue@test', 'typing', { { name = 'keys' } })") end
        play(ann, 1, 'typing')
        sim:advance(6000)
        expect((heard(ben))):is('keys')
        expect(ben:eval('{{sounds}}', 'return Stopped')):count(0)
        ann:eval('{{name}}', 'ClearPedTasks(PlayerPedId())')
        sim:advance(500)
        expect(ben:eval('{{sounds}}', 'return Stopped')):equals({ 1 })
    end)

    it('do no harm without the resource that has them', function()
        sim:stop('{{sounds}}')
        play(ann, 1)
        sim:advance(3000)
        expect(ann:eval('{{name}}', "return IsEntityPlayingAnim(PlayerPedId(), 'cue@test', 'four_seconds', 3) and true")):is(true)
    end)
end)

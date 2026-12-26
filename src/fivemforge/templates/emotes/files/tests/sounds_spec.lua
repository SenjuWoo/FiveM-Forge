local RESOURCE = '{{name}}'

-- Stands in for the resource with the sounds.
local BANK = [[
    Played = {}
    exports('play', function(sound) Played[#Played + 1] = sound return #Played end)
    exports('stop', function() end)
]]

describe('an emote with sounds', function()
    it('is heard by everybody near, every time it plays', function()
        local sim = Sim.new({ stubs = { ['{{sounds}}'] = { client = BANK } } })
        local ann, ben = sim:join('Ann'):login(), sim:join('Ben'):login()
        ann:setCoords(200.0, 200.0, 30.0)
        ben:setCoords(203.0, 200.0, 30.0)

        local knock = sim:eval(RESOURCE, "for _, e in ipairs(Config.Emotes) do if e.dict == 'timetable@jimmy@doorknock@' then return e end end")
        ann:eval(RESOURCE, [[
            local dict, clip = ...
            CreateThread(function()
                RequestAnimDict(dict)
                while not HasAnimDictLoaded(dict) do Wait(0) end
                TaskPlayAnim(PlayerPedId(), dict, clip, 4.0, 4.0, -1, 0, 0.0, false, false, false)
            end)
        ]], knock.dict, knock.clip)
        sim:advance(4000)
        for _, player in ipairs({ ann, ben }) do
            expect(player:eval('{{sounds}}', 'return Played')):equals({ knock.sounds[1].name })
        end
    end)

    it('names a moment within the clip', function()
        local sim = Sim.new()
        for _, emote in ipairs(sim:eval(RESOURCE, 'return Config.Emotes')) do
            for _, cue in ipairs(emote.sounds or {}) do
                expect(type(cue.name)):is('string')
                expect(cue.at == nil or cue.at >= 0 and cue.at < 1):is(true)
            end
        end
    end)
end)

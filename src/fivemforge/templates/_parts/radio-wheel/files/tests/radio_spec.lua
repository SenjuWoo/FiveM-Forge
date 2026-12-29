describe('{{name}}', function()
    it('names every station and title, and starts programmes on the clock of the server', function()
        local sim = Sim.new()
        local texts, forced = sim:watch('AddTextEntry'), sim:watch('ForceMusicTrackList')
        local player = sim:join('Driver')
        sim:advance(1000)
        local radio = player:eval('{{name}}', 'Radio')
        local want, programmes = 0, 0
        for _, station in ipairs(radio.stations) do
            want = want + 1
            for _ in pairs(station.titles) do want = want + 2 end
            if station.list then programmes = programmes + 1 end
        end
        expect(#texts):is(want)
        expect(#forced):is(programmes)
    end)
end)

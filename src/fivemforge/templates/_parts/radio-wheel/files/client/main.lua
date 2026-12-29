-- Names on the wheel, titles while a song plays, and the same second of a programme for everybody.
CreateThread(function()
    for _, station in ipairs(Radio.stations) do
        AddTextEntry(station.name, station.label)
        for id, song in pairs(station.titles) do
            AddTextEntry(id .. 'S', song[1])
            AddTextEntry(id .. 'A', song[2])
        end
    end
    for _, name in ipairs(Radio.hide) do SetRadioStationIsVisible(name, false) end

    while not NetworkIsSessionStarted() do Wait(100) end -- before that the clock is not the one of the server
    for _, station in ipairs(Radio.stations) do
        if station.list then ForceMusicTrackList(station.name, station.list, GetNetworkTimeAccurate()) end
    end
end)

AddEventHandler('onResourceStop', function(name)
    if name ~= GetCurrentResourceName() then return end
    for _, station in ipairs(Radio.hide) do SetRadioStationIsVisible(station, true) end
end)

-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Key = 'PERIOD' -- the driver's key for the next station; every player can change it under Settings > Key Bindings > FiveM

-- `file` is a sound in web/music (mp3, ogg, opus, wav, flac or m4a). It loops, and everyone hears the same moment of it.
-- `url` is a web stream (https). Every player's own PC connects to it, so whoever runs it sees the players' addresses.
-- `wheel` is a station of the game's radio wheel without sound of its own; the driver can choose this one there too.
--   Make it with: fivemforge audio radio new resources/<name> --silent --label "My FM"
Config.Stations = {
--@if wheel=
    { id = 'tape', label = 'House tape', file = 'tape.ogg' },
--@end
--@if wheel!=
    { id = 'tape', label = 'House tape', file = 'tape.ogg', wheel = '{{wheel}}' },
--@end
    -- { id = 'stream', label = 'My stream', url = 'https://example.com/live.mp3' },
}

-- Loudspeakers at fixed places. `station` plays from the start; without it the speaker waits for the command or an export.
Config.Speakers = {
    pier = { coords = vector3(-1650.6, -1123.2, 14.3), distance = 40.0, volume = 0.8, station = 'tape' },
}

Config.Vehicle = {
    distance = 25.0, -- how far a vehicle's radio reaches outside, in metres
    volume = 0.7, -- inside
    outside = 0.5, -- the share of it that gets out
}

-- Only the server reads this file. Kinds of weather: EXTRASUNNY CLEAR CLOUDS OVERCAST SMOG FOGGY CLEARING RAIN THUNDER
-- NEUTRAL SNOW SNOWLIGHT BLIZZARD XMAS HALLOWEEN. XMAS lets snow lie on the ground.
Config = Config or {}

Config.Weather = {
    minutes = { 15, 40 }, -- how long one kind stays
    -- What comes after what: one of the list, written twice comes twice as often.
    after = {
        EXTRASUNNY = { 'EXTRASUNNY', 'CLEAR', 'CLEAR', 'SMOG' },
        CLEAR = { 'EXTRASUNNY', 'CLOUDS', 'CLOUDS' },
        CLOUDS = { 'CLEAR', 'OVERCAST', 'FOGGY' },
        OVERCAST = { 'CLOUDS', 'RAIN', 'CLEARING' },
        FOGGY = { 'CLOUDS', 'CLEAR' },
        SMOG = { 'EXTRASUNNY', 'CLEAR' },
        RAIN = { 'CLEARING', 'THUNDER', 'OVERCAST' },
        THUNDER = { 'RAIN', 'CLEARING' },
        CLEARING = { 'CLEAR', 'CLOUDS' },
    },
    first = 'CLEAR',

    -- Events. every: hours between two of them; warn: minutes between the message and the weather; dark: street lights and houses go out.
    every = { 3, 6 },
    warn = 5,
    events = {
        storm = { weather = 'THUNDER', minutes = 15, wind = 12.0, dark = true, text = 'weather_storm' },
        fog = { weather = 'FOGGY', minutes = 20, text = 'weather_fog' },
        snow = { weather = 'XMAS', minutes = 45, text = 'weather_snow', only = { 12, 1, 2 } }, -- only in these months
    },

    -- When one of these runs, it owns the weather and this module does nothing.
    others = { 'qb-weathersync', 'Renewed-Weathersync', 'cd_easytime', 'vSync', 'vsync', 'weathersync', 'av_weather' },
}

Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Sign = 'green' -- the colour of the signs: green, blue, brown or black (web/base.css)
Config.Languages = { -- what a player can choose: file name in locales/ and the name to show
    { id = 'en', label = 'English' },
    { id = 'de', label = 'Deutsch' },
}

---Shows and the episodes in them. `file` is a file in web/audio/, or a full http(s) link for a stream.
Config.Shows = {
    {
        id = 'mornings',
        title = 'Morning Drive',
        author = 'Los Santos Local',
        episodes = {
            { id = 'ep1', title = 'Episode 1: The long way round', file = 'episode.ogg' },
            { id = 'ep2', title = 'Episode 2: Empty streets', file = 'episode.ogg' },
        },
    },
}

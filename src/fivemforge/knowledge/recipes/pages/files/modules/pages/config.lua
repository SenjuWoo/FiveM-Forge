Config = Config or {}

Config.Sign = 'green' -- colour of the signs: green, blue, brown or black
Config.Languages = { en = 'English', de = 'Deutsch', es = 'Español' } -- what a player can choose in a page; one file for each in locales/
Config.Locale = GetConvar('ox:locale', 'en') -- the language before anybody chooses: setr ox:locale "de" in server.cfg

-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Sign = 'green' -- the colour of the signs: green, blue, brown or black (web/base.css)
--@if kind=panel,tablet

Config.Languages = { -- what a player can choose: file name in locales/ and the name to show
    { id = 'en', label = 'English' },
    { id = 'de', label = 'Deutsch' },
}
--@end
--@if kind=panel

Config.Key = 'F5' -- the default; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=tablet

Config.Key = 'F6' -- the default; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=shop

Config.Key = 'E' -- the default; every player can change it under Settings > Key Bindings > FiveM
--@else

Config.Demo = false -- true adds the command /{{ident}}_demo, which shows every dialog once
--@end

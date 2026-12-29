-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Accent = nil -- a colour of your own for buttons and marks, such as '#ff5a1f'; nil: the one of the look (web/kit/look.css)
--@if kind!=scoreboard,toasts,sign
--@if look=glass
Config.Blur = true -- blurs the game behind the page while it is open
--@else
Config.Blur = false -- true blurs the game behind the page while it is open
--@end
--@end
--@if kind=panel,tablet,records

Config.Languages = { -- what a player can choose: file name in locales/ and the name to show
    { id = 'en', label = 'English' },
    { id = 'de', label = 'Deutsch' },
}
--@end
--@if kind=panel

Config.Key = 'F5' -- the default; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=tablet,records

Config.Key = 'F6' -- the default; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=shop

Config.Key = 'E' -- the default; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=inventory

Config.Key = 'F2' -- the default; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=scoreboard

Config.Key = 'F10' -- held to see the board; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=wheel

Config.Key = 'F1' -- held to choose; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=map

Config.Key = 'F9' -- the default; every player can change it under Settings > Key Bindings > FiveM
--@else if kind=dialog

Config.Demo = false -- true adds the command /{{ident}}_demo, which shows every dialog once
--@end

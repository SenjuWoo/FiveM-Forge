-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Accent = nil -- a colour of your own for buttons and marks, such as '#ff5a1f'; nil: the one of the look (web/kit/look.css)
--@if framework!=standalone
Config.Price = 5 -- what a round costs; 0 is free
Config.Account = 'cash' -- cash or bank
--@end

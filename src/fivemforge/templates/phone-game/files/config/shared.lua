-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Accent = nil -- a colour of your own for buttons and marks, such as '#ff5a1f'; nil: the one of the look (web/kit/look.css)
Config.Command = '{{ident}}' -- opens the game without a phone script; with one, players open it there

-- How the app shows up in a phone. The picture is web/icon.svg.
Config.App = {
    name = '{{title}}',
    about = 'Play a round, beat the records, challenge your friends.',
    maker = '{{author}}',
    installed = true, -- false: players find it in the store of the phone
    game = true, -- lb-phone and others list it under games
    colour = '#1d2030', -- behind the icon, where a phone asks for it
}

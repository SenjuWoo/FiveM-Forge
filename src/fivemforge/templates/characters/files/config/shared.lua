-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Languages = { { id = 'en', label = 'English' }, { id = 'de', label = 'Deutsch' } }
Config.Accent = nil -- a colour of your own for buttons and marks, such as '#ff5a1f'; nil: the one of the look (web/kit/look.css)

--@if framework=qbox
-- The number of characters and the starter items are in qbx_core/config.
Config.CanDelete = true -- false only hides the button: qbx_core deletes for whoever asks about an own character
--@else
Config.Slots = 4 -- characters per player
Config.CanDelete = true
--@end
Config.NameLength = { Min = 2, Max = 20 }
Config.BirthYears = { Min = 1930, Max = 2007 }

Config.Models = { male = `mp_m_freemode_01`, female = `mp_f_freemode_01` } -- a character without a saved look
--@if framework=standalone

-- The appearance resource. It has to export startPlayerCustomization and setPedAppearance, as illenium-appearance does.
-- Without one, characters wear the first clothes of the game.
Config.Editor = 'illenium-appearance'
--@end

-- Where the character stands while the player chooses, and the camera in front of it. Everybody is alone there.
Config.Scene = {
    Ped = vec4(969.25, 72.61, 116.18, 276.55),
    Camera = vec4(972.2, 72.9, 116.68, 97.27),
}

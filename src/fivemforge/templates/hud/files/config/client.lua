Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Accent = nil -- a colour of your own for buttons and marks, such as '#ff5a1f'; nil: the one of the look (web/kit/look.css)
Config.Languages = { -- what a player can choose: file name in locales/ and the name to show
    { id = 'en', label = 'English' },
    { id = 'de', label = 'Deutsch' },
}

-- What a player sees until they change it: 'always', 'needed' (only when it matters) or 'never'.
Config.Show = {
    health = 'always',
    armour = 'needed',
    hunger = 'needed',
    thirst = 'needed',
    stress = 'needed',
    air = 'needed',
    voice = 'always',
    vehicle = 'always',
    compass = 'always',
    street = 'always',
    job = 'always',
    cash = 'always',
    bank = 'needed', -- for a moment after it changed
    id = 'always', -- the number other players see and admins ask for
}

Config.Currency = '$%s'
Config.Map = 'always' -- the minimap: 'always', 'vehicle' (only in a vehicle) or 'never'
Config.HideGameBars = true -- hides the game's own health and armour bars, street and area names

---Fuel in percent. Most fuel scripts keep the game's own fuel level between 0 and 100; change this when yours has an export instead.
---@param vehicle integer
---@return number
function Config.Fuel(vehicle)
    return GetVehicleFuelLevel(vehicle)
end

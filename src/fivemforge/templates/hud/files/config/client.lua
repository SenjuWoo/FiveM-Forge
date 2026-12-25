Config = {}

Config.Locale = 'en' -- a file in locales/
Config.Sign = 'green' -- the colour of the signs: green, blue, brown or black (web/base.css)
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
}

Config.Map = 'always' -- the minimap: 'always', 'vehicle' (only in a vehicle) or 'never'
Config.HideGameBars = true -- hides the game's own health and armour bars, street and area names

---Fuel in percent. Most fuel scripts keep the game's own fuel level between 0 and 100; change this when yours has an export instead.
---@param vehicle integer
---@return number
function Config.Fuel(vehicle)
    return GetVehicleFuelLevel(vehicle)
end

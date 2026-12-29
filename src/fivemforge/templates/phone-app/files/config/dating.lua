-- What a player can choose for the profile: a name from web/kit/icons.js, and the word shown beside it.
---@type { id: string, label: string, icon: string }[]
Config.Interests = {
    { id = 'cars', label = 'Cars', icon = 'car' },
    { id = 'food', label = 'Good food', icon = 'chef-hat' },
    { id = 'music', label = 'Music', icon = 'music' },
    { id = 'outdoors', label = 'Outdoors', icon = 'mountain' },
    { id = 'sport', label = 'Sport', icon = 'barbell' },
    { id = 'nights', label = 'Night life', icon = 'glass-cocktail' },
    { id = 'pets', label = 'Pets', icon = 'paw' },
    { id = 'films', label = 'Films', icon = 'device-tv' },
}
Config.Age = { least = 18, most = 90 } -- for adult characters
Config.Letters = { about = 160, message = 240 }
Config.Kept = 100 -- messages of a match

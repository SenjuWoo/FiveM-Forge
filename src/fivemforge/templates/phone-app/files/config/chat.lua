-- icon: a name from web/kit/icons.js (`fivemforge ui icons <word>` finds more)
---@type { id: string, label: string, about: string, icon: string, colour: string }[]
Config.Rooms = {
    { id = 'city', label = 'City Talk', about = 'Everything and nothing', icon = 'building-skyscraper', colour = '#2f7fe0' },
    { id = 'market', label = 'Buy and Sell', about = 'Cars, tools, favours', icon = 'tag', colour = '#c4741a' },
    { id = 'jobs', label = 'Work', about = 'Who needs a hand?', icon = 'briefcase', colour = '#2c8f5c' },
    { id = 'night', label = 'After Dark', about = 'Parties and other plans', icon = 'moon-stars', colour = '#8a4fd0' },
}
Config.Kept = 80 -- messages of a room
Config.Letters = 240 -- the longest message

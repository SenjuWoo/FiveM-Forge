-- Only the server reads this file: players would see here what pays best.
-- activity: what counts; label: a text with %d for the number, or a key from locales/. The reward: see modules/reward.
Config.Daily.tasks = {
    day = {
        { activity = 'playing', amount = 3, label = 'daily_playing', reward = { cash = 200 } },
        { activity = 'playing', amount = 6, label = 'daily_playing', reward = { cash = 400 } },
        { activity = 'any', amount = 10, label = 'daily_any', reward = { cash = 300 } },
        { activity = 'fishing', amount = 8, label = 'daily_fishing', reward = { cash = 300 } },
        { activity = 'hunting', amount = 4, label = 'daily_hunting', reward = { cash = 350 } },
        { activity = 'mining', amount = 15, label = 'daily_mining', reward = { cash = 300 } },
        { activity = 'forestry', amount = 10, label = 'daily_forestry', reward = { cash = 300 } },
        { activity = 'farming', amount = 10, label = 'daily_farming', reward = { cash = 300 } },
        { activity = 'crafting', amount = 5, label = 'daily_crafting', reward = { cash = 250 } },
        { activity = 'delivery', amount = 2, label = 'daily_delivery', reward = { cash = 350 } },
        { activity = 'mission', amount = 1, label = 'daily_mission', reward = { cash = 350 } },
        { activity = 'race', amount = 1, label = 'daily_race', reward = { cash = 250 } },
    },
    week = {
        { activity = 'playing', amount = 30, label = 'daily_playing', reward = { bank = 2000 } },
        { activity = 'any', amount = 60, label = 'daily_any', reward = { bank = 2000 } },
        { activity = 'fishing', amount = 50, label = 'daily_fishing', reward = { bank = 2500 } },
        { activity = 'mining', amount = 80, label = 'daily_mining', reward = { bank = 2500 } },
        { activity = 'crafting', amount = 25, label = 'daily_crafting', reward = { bank = 2000 } },
        { activity = 'delivery', amount = 10, label = 'daily_delivery', reward = { bank = 2500 } },
        { activity = 'mission', amount = 6, label = 'daily_mission', reward = { bank = 2500 } },
    },
}

-- When all tasks of a day were collected on this many days in a row.
Config.Daily.streak = {
    [3] = { bank = 500 },
    [7] = { bank = 1500 },
    [30] = { bank = 10000 },
}

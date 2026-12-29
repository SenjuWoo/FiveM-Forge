Config = Config or {}

Config.Skills = {
    command = 'skills', -- what a player types to see them
    highest = 20, -- the last level
    first = 100, -- points for the first level
    growth = 1.15, -- every next level needs this many times more

    -- label: a text, or a key from locales/. activity: what makes it grow. points: for each time.
    -- Only skills whose activity exists in this resource are shown; one without an activity grows by Skills.add alone.
    list = {
        fishing = { label = 'skill_fishing', activity = 'fishing', points = 10 },
        hunting = { label = 'skill_hunting', activity = 'hunting', points = 20 },
        mining = { label = 'skill_mining', activity = 'mining', points = 8 },
        farming = { label = 'skill_farming', activity = 'farming', points = 8 },
        forestry = { label = 'skill_forestry', activity = 'forestry', points = 8 },
        crafting = { label = 'skill_crafting', activity = 'crafting', points = 15 },
        driving = { label = 'skill_driving', activity = 'delivery', points = 15 },
        crime = { label = 'skill_crime', activity = 'robbery', points = 25 },
    },
}

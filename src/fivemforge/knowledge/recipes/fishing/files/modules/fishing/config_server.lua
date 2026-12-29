-- Only the server reads this file.
Config.Fishing.seconds = { 6, 15 } -- shortest and longest wait for a bite
Config.Fishing.level = 2 -- how hard the game is, 1 to 5

-- What bites. chance: bigger numbers come more often. needs: when or who, see modules/conditions.
Config.Fishing.fish = {
    sea = {
        { chance = 45, reward = { items = { sardine = 1 } } },
        { chance = 35, reward = { items = { mackerel = 1 } } },
        { chance = 15, reward = { items = { old_boot = 1 } } },
        { chance = 5, reward = { items = { tuna = 1 } }, needs = { hour = { 18, 6 } } }, -- only in the evening and at night
    },
    lake = {
        { chance = 75, reward = { items = { trout = 1 } } },
        { chance = 25, reward = { items = { old_boot = 1 } } },
    },
}

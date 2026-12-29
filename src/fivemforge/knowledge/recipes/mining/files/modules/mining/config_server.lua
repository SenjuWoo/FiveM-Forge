Config.Gather.yield.mining = {
    times = 4, -- how often a face gives something before it is empty
    back = 180, -- seconds until it is full again
    breaks = 2, -- percent: how often the pickaxe breaks
    needs = {}, -- for example { skill = { mining = 3 } } with the module skills
    game = false, -- for example { 'timing', level = 2 } with the module minigames
    reward = {
        oneOf = { -- bigger numbers come more often
            { chance = 50, items = { stone = { 1, 3 } } },
            { chance = 25, items = { coal = { 1, 2 } } },
            { chance = 17, items = { iron_ore = { 1, 2 } } },
            { chance = 6, items = { gold_ore = 1 } },
            { chance = 2, items = { uncut_ruby = 1 } },
        },
    },
}

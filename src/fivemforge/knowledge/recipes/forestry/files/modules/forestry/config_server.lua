Config.Gather.yield.forestry = {
    times = 2, -- logs until the tree is gone for a while
    back = 300, -- seconds until it can be cut again
    breaks = 1, -- percent: how often the axe breaks
    needs = {},
    game = false,
    reward = { items = { wood_log = 1 }, oneOf = { { chance = 70 }, { chance = 30, items = { tree_bark = { 1, 2 } } } } },
}

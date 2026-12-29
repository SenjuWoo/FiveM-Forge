-- Only the server reads this file.
Config.RobberyRules = {
    police = 0, -- officers on duty; set at least 2 on a server with police
    jobs = { 'police' }, -- which jobs count
    needs = { item = 'lockpick' }, -- who may begin (modules/conditions)
    breaks = 50, -- percent: how often the tool of `needs` is gone afterwards
    game = { 'lockpick', level = 2 }, -- a game of the module minigame, or false
    seconds = 6, -- for breaking in
    open = 180, -- seconds to empty the spots
    empty = 12, -- seconds for one spot
    rest = 1800, -- seconds until the same place can be robbed again
    pause = 300, -- seconds until the next place can be robbed anywhere
    reward = { cash = { 300, 900 } }, -- for each spot
    -- Other values for one place: places = { innocence = { reward = { cash = { 500, 1200 } }, police = 3 } }
    places = {},
}

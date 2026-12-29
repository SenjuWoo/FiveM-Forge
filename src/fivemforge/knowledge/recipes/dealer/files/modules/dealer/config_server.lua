-- What a dealer takes and sells, under his id. Only the server reads this file.
--   buys: price for the first piece; fall: share of the price every piece takes away; floor: it never drops below this share;
--         hours: until half of the fall is forgotten
--   sells: the price
--   needs: who may trade, for example { hour = { 22, 5 } }; alert: percent, how often a sale brings the police (module dispatch-alert)
Config.Trade = {
    rosa = {
        text = 'Fresh fish, meat, vegetables, metal. I take what the hills give.',
        buys = {
            sardine = { price = 12, fall = 0.005, floor = 0.4, hours = 2 },
            mackerel = { price = 22, fall = 0.005, floor = 0.4, hours = 2 },
            trout = { price = 30, fall = 0.005, floor = 0.4, hours = 2 },
            tuna = { price = 180, fall = 0.02, floor = 0.4, hours = 4 },
            raw_meat = { price = 25, fall = 0.005, floor = 0.4, hours = 2 },
            animal_hide = { price = 60, fall = 0.01, floor = 0.4, hours = 3 },
            cabbage = { price = 18, fall = 0.005, floor = 0.4, hours = 2 },
            pumpkin = { price = 40, fall = 0.005, floor = 0.4, hours = 2 },
            wood_log = { price = 25, fall = 0.005, floor = 0.4, hours = 2 },
            iron_ore = { price = 28, fall = 0.005, floor = 0.4, hours = 2 },
            gold_ore = { price = 120, fall = 0.02, floor = 0.4, hours = 4 },
            uncut_ruby = { price = 400, fall = 0.04, floor = 0.4, hours = 6 },
        },
        sells = {
            fishing_rod = 150, fish_bait = 4, pickaxe = 200, axe = 180, hunting_knife = 120, watering_can = 60, cabbage_seed = 5, pumpkin_seed = 9,
        },
        needs = {},
        alert = 0,
    },
}
Config.TradeMost = 50 -- pieces in one go

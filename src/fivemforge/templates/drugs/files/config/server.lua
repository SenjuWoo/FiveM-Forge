-- Loaded on the server only: players never see these values.

---@type { item: string, label: string, count: integer[], price: integer[] }[] count and price per piece from - to
Config.Products = {
    { item = 'weed_bag', label = 'weed', count = { 1, 4 }, price = { 60, 90 } },
    { item = 'coke_bag', label = 'cocaine', count = { 1, 2 }, price = { 140, 200 } },
    { item = 'meth_bag', label = 'meth', count = { 1, 3 }, price = { 110, 160 } },
}

Config.Account = 'cash'
Config.PayAsItem = false -- the name of an item instead, one piece per dollar: 'black_money' with ox_inventory

Config.RefuseChance = 25 -- percent of the people who are not interested
Config.CallChance = 40 -- percent of those who call the police

Config.PoliceJobs = { police = true }
Config.MinPolice = 0 -- on duty, or nobody buys
Config.PoliceBonus = 5 -- percent more money for every officer on duty
Config.MaxBonus = 50 -- percent at most

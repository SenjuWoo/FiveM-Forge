-- Only the server reads this file.
Config.Farming.owner = false -- true: only the one who planted may harvest, for a day after it is ripe
Config.Farming.wet = 20 -- minutes that watering lasts; a dry plant does not grow
Config.Farming.needs = {} -- who may farm

-- minutes: watered time until it is ripe
Config.Farming.harvest = {
    cabbage_seed = { minutes = 30, reward = { items = { cabbage = { 2, 4 } } } },
    pumpkin_seed = { minutes = 60, reward = { items = { pumpkin = { 1, 3 } } } },
}

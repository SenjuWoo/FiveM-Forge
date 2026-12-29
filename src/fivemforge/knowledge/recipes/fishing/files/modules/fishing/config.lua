Config = Config or {}

Config.Fishing = {
    command = 'fish', -- starts it like using the rod does
    rod = 'fishing_rod', -- the item
    bait = 'fish_bait', -- one is used for each bite; false: no bait
    -- radius: metres around the place. fish: a list in config_server.lua
    places = {
        { label = 'fishing_sea', coords = vector3(-1850.0, -1242.0, 8.6), radius = 90.0, fish = 'sea' },
        { label = 'fishing_lake', coords = vector3(1299.2, 4216.5, 33.9), radius = 90.0, fish = 'lake' },
    },
    blip = { sprite = 68, colour = 3 },
}

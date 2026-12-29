Config = Config or {}

Config.Crafting = {
    benches = {
        {
            id = 'workbench', -- its recipes are under this name in config_server.lua
            label = 'crafting_bench',
            coords = vector3(1112.29, -2009.9, 31.46),
            radius = 1.8,
            blip = { sprite = 566, colour = 5 }, -- or false
        },
    },
}

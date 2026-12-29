Config = Config or {}

Config.Missions = {
    command = 'mission', -- shows the running mission and gives it up
    keep = 300, -- seconds a mission waits for somebody whose game crashed

    -- People who offer missions. What they offer is in config_server.lua, under the names listed here.
    givers = {
        {
            id = 'otis',
            name = 'Otis',
            model = 's_m_m_dockwork_01',
            coords = vector4(2403.51, 3127.95, 48.15, 270.0),
            scenario = 'WORLD_HUMAN_CLIPBOARD',
            missions = { 'scrap_run' },
            blip = false, -- or { sprite = 280, colour = 5 }
        },
    },
}

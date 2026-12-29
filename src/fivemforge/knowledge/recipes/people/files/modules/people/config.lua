Config = Config or {}

-- Where people stand. What they say is in config_server.lua, under the same id.
Config.People = {
    {
        id = 'marlon',
        name = 'Marlon',
        model = 'a_m_m_farmer_01',
        coords = vector4(2351.5, 3132.96, 48.2, 90.0), -- the ground there, and where he looks
        scenario = 'WORLD_HUMAN_SMOKING',
        blip = false, -- or { sprite = 280, colour = 5 }
    },
}

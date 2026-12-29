Config = Config or {}

-- Where dealers stand. With several places a dealer moves to another one every `moves` hours; false: he stays at the first.
Config.Dealer = {
    {
        id = 'rosa',
        name = 'Rosa',
        model = 'a_f_m_salton_01',
        scenario = 'WORLD_HUMAN_CLIPBOARD',
        moves = false,
        places = { vector4(1309.0, 4362.0, 41.5, 260.0) },
        blip = { sprite = 500, colour = 2 }, -- false for somebody whom players have to find
    },
}

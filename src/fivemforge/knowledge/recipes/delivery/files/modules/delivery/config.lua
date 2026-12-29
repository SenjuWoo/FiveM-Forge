Config.Delivery = {
    van = vector4(133.2, -3210.5, 5.4, 270.0), -- where the van appears
}

-- The depot: a giver of the module missions.
Config.Missions.givers[#Config.Missions.givers + 1] = {
    id = 'depot',
    name = 'Marta',
    model = 's_m_m_dockwork_01',
    coords = vector4(153.68, -3211.88, 5.91, 274.5),
    scenario = 'WORLD_HUMAN_CLIPBOARD',
    missions = { 'delivery' },
    blip = { sprite = 478, colour = 5 },
}

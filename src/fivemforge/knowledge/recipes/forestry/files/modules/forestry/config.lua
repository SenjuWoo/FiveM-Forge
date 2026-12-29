Config.Gather.list.forestry = {
    label = 'forestry_do',
    icon = 'fa-solid fa-tree',
    spots = {
        vector3(-504.47, 5392.09, 75.82),
        vector3(-510.08, 5389.07, 73.71),
        vector3(-558.32, 5418.99, 62.78),
        vector3(-561.46, 5420.48, 62.39),
        vector3(-578.97, 5427.36, 58.54),
    },
    radius = 2.0,
    tool = 'axe', -- the item a player needs, or false
    seconds = 9,
    anim = { dict = 'melee@hatchet@streamed_core', clip = 'plyr_rear_takedown_b', flag = 1 },
    prop = { model = 'w_me_hatchet', bone = 57005, pos = vector3(0.1, 0.0, 0.0), rot = vector3(-80.0, 0.0, 0.0) },
    blip = { sprite = 77, colour = 2, label = 'forestry_blip' },
}

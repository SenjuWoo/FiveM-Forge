Config.Gather.list.mining = {
    label = 'mining_do',
    icon = 'fa-solid fa-gem',
    spots = {
        vector3(-593.9, 2076.57, 131.27),
        vector3(-592.11, 2069.46, 131.13),
        vector3(-589.57, 2054.82, 130.27),
    },
    radius = 2.0,
    tool = 'pickaxe', -- the item a player needs, or false
    seconds = 8,
    anim = { dict = 'melee@large_wpn@streamed_core', clip = 'ground_attack_on_spot', flag = 1 },
    prop = { model = 'prop_tool_pickaxe', bone = 57005, pos = vector3(0.08, -0.4, -0.10), rot = vector3(80.0, -20.0, 175.0) },
    blip = { sprite = 618, colour = 5, label = 'mining_blip' },
}

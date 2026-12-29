-- The machines of the game's casino arcade. Each kind has a glass of its own, so five different games can run next to each other;
-- machines of the same kind show the same picture when they stand close together.
---@type table<string, { body: integer, glass: integer, target: string }>
Config.Machines = {
    classic = { body = `vw_prop_vw_arcade_01a`, glass = `vw_prop_vw_arcade_01_screen`, target = 'arcade_01a_screen' },
    two = { body = `vw_prop_vw_arcade_02a`, glass = `vw_prop_vw_arcade_02_screen`, target = 'arcade_02a_screen' },
    three = { body = `vw_prop_vw_arcade_02b`, glass = `vw_prop_vw_arcade_02b_screen`, target = 'arcade_02b_screen' },
    four = { body = `vw_prop_vw_arcade_02c`, glass = `vw_prop_vw_arcade_02c_screen`, target = 'arcade_02c_screen' },
    five = { body = `vw_prop_vw_arcade_02d`, glass = `vw_prop_vw_arcade_02d_screen`, target = 'arcade_02d_screen' },
}

-- Machines that always stand there. Easier: walk to the place and type  /{{ident}}_place snake classic  (see README.md).
-- coords: x, y, the height of the floor, and the direction: with 0.0 the player looks north at the glass.
---@type { coords: vector4, machine: string, game: string }[]
Config.Cabinets = {
--@if game=all
    { coords = vector4(-1640.0, -1040.0, 12.15, 0.0), machine = 'classic', game = 'snake' },
    { coords = vector4(-1638.8, -1040.0, 12.15, 0.0), machine = 'two', game = 'shooter' },
    { coords = vector4(-1637.6, -1040.0, 12.15, 0.0), machine = 'three', game = 'racer' },
--@else
    { coords = vector4(-1640.0, -1040.0, 12.15, 0.0), machine = 'classic', game = '{{game}}' },
--@end
}

Config.Distance = { -- metres
    stand = 60.0, -- the machine is built
    light = 12.0, -- its glass is lit: every lit kind of machine is one more page that runs
    play = 1.6,
}

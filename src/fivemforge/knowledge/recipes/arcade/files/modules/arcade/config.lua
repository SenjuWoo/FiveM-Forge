Config = Config or {}

Config.Arcade = {
    command = 'arcade', -- false: only at the machines
    machines = {}, -- places of machines, for example { vector3(339.0, -910.0, 29.2) }
    games = { 'snake', 'blocks', 'lanes', 'four' }, -- which ones, in this order
    distance = 6.0, -- metres to somebody you play against
    seconds = 30, -- for one move in four in a row
}

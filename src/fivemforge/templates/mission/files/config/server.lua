-- Loaded on the server only: players never see these values.
Config.Minutes = 25 -- to bring the truck back
Config.Cooldown = 45 -- minutes until the same character gets the next mission

Config.Reward = { account = 'cash', amount = 2500 } -- for an undamaged truck; damage lowers it, down to half
Config.Truck = 'mule'

Config.Guard = {
    model = 'g_m_y_lost_01',
    weapon = 'WEAPON_PISTOL',
    accuracy = 30, -- percent
}

---Same order as Config.Sites: where the truck stands, and the guards around it.
---@type { truck: vector4, guards: vector4[] }[]
Config.Spots = {
    {
        truck = vector4(-998.37, -2985.01, 13.95, 61.09),
        guards = { vector4(-994.0, -2989.0, 13.95, 240.0), vector4(-1003.0, -2981.0, 13.95, 60.0), vector4(-993.0, -2981.0, 13.95, 330.0) },
    },
    {
        truck = vector4(-1270.01, -3377.53, 14.33, 329.25),
        guards = { vector4(-1265.0, -3374.0, 13.95, 330.0), vector4(-1275.0, -3381.0, 13.95, 150.0), vector4(-1274.0, -3372.0, 13.95, 60.0) },
    },
    {
        truck = vector4(1742.83, 3266.83, 41.24, 102.64),
        guards = { vector4(1738.0, 3270.0, 41.2, 60.0), vector4(1748.0, 3263.0, 41.2, 240.0), vector4(1739.0, 3261.0, 41.2, 150.0) },
    },
}

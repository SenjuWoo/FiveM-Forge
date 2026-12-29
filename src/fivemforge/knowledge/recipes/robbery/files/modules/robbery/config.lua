Config = Config or {}

-- Places that can be robbed. open: where it begins. spots: what can be emptied after that.
Config.Robbery = {
    innocence = {
        label = '24/7 Innocence Blvd',
        open = vector3(24.47, -1344.99, 29.49),
        spots = { vector3(24.47, -1344.99, 29.49), vector3(24.45, -1347.37, 29.49), vector3(28.21, -1339.14, 29.49) },
    },
    grove = {
        label = 'LTD Grove Street',
        open = vector3(-47.24, -1757.65, 29.53),
        spots = { vector3(-47.24, -1757.65, 29.53), vector3(-48.59, -1759.21, 29.59) },
    },
    mirror = {
        label = 'LTD Mirror Park',
        open = vector3(1165.05, -324.49, 69.2),
        spots = { vector3(1165.05, -324.49, 69.2), vector3(1164.7, -322.6, 69.2) },
    },
}

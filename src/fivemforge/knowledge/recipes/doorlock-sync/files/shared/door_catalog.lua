-- Sample interior door catalog. Replace with:
--   fivemforge map doors <mlo resource> --out shared/door_catalog.lua
DoorCatalog = {
    interior = 'sample_interior',
    doors = {
        {
            id = 'sample_front_double',
            label = 'outside <-> lobby',
            kind = 'swing',
            entitySet = nil,
            coords = vector3(434.7, -982.0, 30.7),
            double = true,
            doors = {
                { model = 159994461, coords = vector3(434.7, -981.3, 30.7), heading = 90.0 },
                { model = 159994461, coords = vector3(434.7, -982.7, 30.7), heading = 270.0 },
            },
        },
        {
            id = 'sample_office_door',
            label = 'lobby <-> office',
            kind = 'swing',
            entitySet = nil,
            model = 320433149,
            coords = vector3(440.1, -985.2, 30.7),
            heading = 0.0,
            double = false,
        },
        {
            id = 'sample_garage_shutter',
            label = 'outside <-> garage',
            kind = 'shutter',
            entitySet = nil,
            model = 2130672747,
            coords = vector3(452.0, -996.4, 25.8),
            heading = 180.0,
            double = false,
        },
        {
            id = 'sample_alt_design',
            label = 'lobby <-> vault',
            kind = 'swing',
            entitySet = 'vault_v2',
            model = 320433149,
            coords = vector3(448.0, -980.0, 30.7),
            heading = 0.0,
            double = false,
        },
    },
}

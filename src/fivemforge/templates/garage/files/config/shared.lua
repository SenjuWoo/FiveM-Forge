-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Distance = 2.0 -- metres from which the list can be opened
Config.StoreRadius = 5.0 -- metres around the parking place
Config.Blip = { sprite = 357, colour = 3, scale = 0.6 }

---@class Garage
---@field label string
---@field take vector3 where the list opens
---@field store vector3 where vehicles are parked
---@field spawns vector4[] the first free one is used

---@type table<string, Garage>
Config.Garages = {
    motel = {
        label = 'Motel Parking',
        take = vector3(274.29, -334.15, 44.92),
        store = vector3(265.96, -332.3, 44.51),
        spawns = { vector4(265.96, -332.3, 44.51, 250.68) },
    },
    casino = {
        label = 'Casino Parking',
        take = vector3(883.96, -4.71, 78.76),
        store = vector3(895.39, -4.75, 78.35),
        spawns = { vector4(895.39, -4.75, 78.35, 146.85) },
    },
    sanandreas = {
        label = 'San Andreas Parking',
        take = vector3(-330.01, -780.33, 33.96),
        store = vector3(-341.57, -767.45, 33.56),
        spawns = { vector4(-341.57, -767.45, 33.56, 92.61) },
    },
}

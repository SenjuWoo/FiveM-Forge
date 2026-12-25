-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Distance = 2.0 -- metres from which the list can be opened
Config.Camera = vector3(3.0, 5.0, 1.2) -- where the camera stands, in metres from the shown vehicle: to its right, in front of it, up

Config.Colours = { -- `fivemforge data vehicle-colours` lists all numbers
    { label = 'Black', id = 0 },
    { label = 'Silver', id = 4 },
    { label = 'White', id = 111 },
    { label = 'Red', id = 27 },
    { label = 'Blue', id = 64 },
    { label = 'Yellow', id = 88 },
}

---@class ShopVehicle
---@field model string spawn name
---@field price integer
--@if framework=own
---@field type string? not needed for a car; `fivemforge data vehicles <model>` has it
--@end
---@field category string
---@field stock integer? how many are sold in all; raise it to sell more

---@class Shop
---@field label string
---@field counter vector3 where the list opens
---@field preview vector4 where the chosen vehicle stands; only the customer sees it
---@field delivery vector4[] a new vehicle appears at the first free place; without one it waits in the garage
---@field testDrive vector4? where a test drive starts; leave it out for a shop without
--@if framework=own
---@field garage string the garage a new vehicle belongs to, by the name your garage script gives it
--@else
---@field garage string? the garage a new vehicle belongs to, by the name your garage script gives it
--@end
---@field blip { sprite: integer, colour: integer, scale: number }? leave it out for a hidden shop
---@field vehicles ShopVehicle[]

---@type table<string, Shop>
Config.Shops = {
    pdm = {
        label = 'Premium Deluxe Motorsport',
        counter = vector3(-32.77, -1095.75, 26.42),
        preview = vector4(-45.65, -1093.66, 25.44, 69.5),
        delivery = {
            vector4(-61.35, -1110.31, 25.86, 71.01),
            vector4(-52.96, -1113.49, 25.87, 71.53),
            vector4(-44.27, -1116.36, 25.87, 71.7),
        },
        testDrive = vector4(-56.79, -1109.85, 26.43, 71.5),
--@if framework=qbox,qbcore
        garage = 'pillboxgarage',
--@end
--@if framework=ox
        garage = 'legion',
--@end
--@if framework=own
        garage = 'motel',
--@end
        blip = { sprite = 326, colour = 3, scale = 0.7 },
        vehicles = {
            { model = 'asbo', price = 12000, category = 'Compacts' },
            { model = 'sultan', price = 38000, category = 'Sedans' },
            { model = 'schafter2', price = 45000, category = 'Sedans' },
            { model = 'baller', price = 62000, category = 'SUVs' },
            { model = 'cavalcade', price = 48000, category = 'SUVs' },
            { model = 'comet2', price = 95000, category = 'Sports', stock = 5 },
--@if framework=own
            { model = 'bati', price = 21000, category = 'Motorcycles', type = 'bike' },
--@else
            { model = 'bati', price = 21000, category = 'Motorcycles' },
--@end
        },
    },
}

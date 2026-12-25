-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.MaxPerPurchase = 50
Config.Distance = 2.0 -- metres from which the clerk can be used

---@class ShopItem
---@field name string the item name in the inventory
---@field label string
---@field price integer
---@field stock integer? pieces the shop holds; without it the shop never runs out

---@class Shop
---@field label string
---@field sells ShopItem[]? what players can buy here
---@field buys ShopItem[]? what players can sell here
---@field jobs table<string, integer>? only these jobs, on duty and from this grade on
---@field ped string
---@field blip { sprite: integer, colour: integer, scale: number }?
---@field locations vector4[] where a clerk stands

---@type table<string, Shop>
Config.Shops = {
    general = {
        label = '24/7',
        ped = 'mp_m_shopkeep_01',
        blip = { sprite = 52, colour = 2, scale = 0.7 },
        locations = {
            vector4(24.47, -1346.62, 29.5, 271.66),
            vector4(-3039.54, 584.38, 7.91, 17.27),
            vector4(-3242.97, 1000.01, 12.83, 357.57),
        },
        sells = {
            { name = 'bandage', label = 'Bandage', price = 40 },
            { name = 'phone', label = 'Phone', price = 450, stock = 10 },
            { name = 'radio', label = 'Radio', price = 250, stock = 10 },
        },
    },
    scrapyard = {
        label = 'Scrapyard',
        ped = 's_m_m_dockwork_01',
        blip = { sprite = 527, colour = 5, scale = 0.7 },
        locations = {
            vector4(2397.42, 3089.44, 49.92, 180.0),
        },
        buys = {
            { name = 'phone', label = 'Phone', price = 120 },
            { name = 'radio', label = 'Radio', price = 60 },
        },
    },
    policeArmoury = {
        label = 'Police armoury',
        ped = 's_m_y_cop_01',
        jobs = { police = 0 },
        locations = {
            vector4(462.23, -981.12, 30.68, 90.0),
        },
        sells = {
            { name = 'bandage', label = 'Bandage', price = 5 },
            { name = 'radio', label = 'Radio', price = 0 },
        },
    },
}

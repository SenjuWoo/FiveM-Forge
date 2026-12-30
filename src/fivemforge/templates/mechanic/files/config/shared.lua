-- Read by the server and by every client: nothing secret in here. The server takes prices from its own copy of this file.
Config = {}

Config.Radius = 4.0 -- metres around the place of a workshop in which the driver gets the menu
Config.StockFactor = 0.0 -- what the original part costs, as a share of the price: 0 gives it back for nothing

---@class Workshop
---@field label string
---@field place vector3 where the vehicle stands
---@field job string? only for people with this job; leave it out and every driver can use it
---@field grade integer? the lowest grade of that job
---@field duty boolean? true: only while on duty
---@field menus string[]? which menus of Config.Menus it offers; leave it out for all
---@field factor number? every price times this
---@field blip { sprite: integer, colour: integer, scale: number }?

---@type table<string, Workshop>
Config.Workshops = {
    customs = {
        label = 'Customs',
        place = vector3(-337.4, -136.9, 38.6),
        blip = { sprite = 72, colour = 5, scale = 0.7 },
    },
    staff = {
        label = 'Workshop of the mechanics',
        place = vector3(-211.6, -1323.9, 30.5),
        job = 'mechanic',
        factor = 0.6,
        blip = { sprite = 446, colour = 47, scale = 0.7 },
    },
}

-- ---- what can be chosen: `fivemforge data vehicle-colours`, `window-tints`, `plates` and `wheel-types` have all numbers ----

Config.Colours = {
    { label = 'Black', value = 0 }, { label = 'Graphite', value = 1 }, { label = 'Silver', value = 4 }, { label = 'White', value = 111 },
    { label = 'Red', value = 27 }, { label = 'Orange', value = 38 }, { label = 'Yellow', value = 88 }, { label = 'Green', value = 53 },
    { label = 'Blue', value = 64 }, { label = 'Light blue', value = 74 }, { label = 'Purple', value = 145 }, { label = 'Pink', value = 135 },
    { label = 'Matte black', value = 12 }, { label = 'Matte white', value = 131 }, { label = 'Chrome', value = 120 },
}
Config.Tints = {
    { label = 'None', value = 0 }, { label = 'Light smoke', value = 3 }, { label = 'Dark smoke', value = 2 }, { label = 'Black', value = 1 },
}
Config.Plates = {
    { label = 'Blue on white 1', value = 0 }, { label = 'Yellow on black', value = 1 }, { label = 'Yellow on blue', value = 2 },
    { label = 'Blue on white 2', value = 3 }, { label = 'Blue on white 3', value = 4 }, { label = 'North Yankton', value = 5 },
}
Config.Neon = { -- red, green, blue; false = off
    { label = 'Off', value = false }, { label = 'White', value = { 222, 222, 255 } }, { label = 'Blue', value = { 2, 21, 255 } },
    { label = 'Electric blue', value = { 3, 83, 255 } }, { label = 'Mint', value = { 0, 255, 140 } }, { label = 'Yellow', value = { 255, 255, 0 } },
    { label = 'Orange', value = { 255, 62, 0 } }, { label = 'Red', value = { 255, 1, 1 } }, { label = 'Purple', value = { 35, 1, 255 } },
}
Config.Headlights = { -- false = the normal bulbs, -1 = xenon white
    { label = 'Normal', value = false }, { label = 'Xenon', value = -1 }, { label = 'Blue', value = 1 }, { label = 'Electric blue', value = 2 },
    { label = 'Mint', value = 3 }, { label = 'Lime', value = 4 }, { label = 'Yellow', value = 5 }, { label = 'Gold', value = 6 },
    { label = 'Orange', value = 7 }, { label = 'Red', value = 8 }, { label = 'Purple', value = 11 },
}
Config.WheelTypes = {
    { label = 'Sport', value = 0 }, { label = 'Muscle', value = 1 }, { label = 'Lowrider', value = 2 }, { label = 'SUV', value = 3 },
    { label = 'Offroad', value = 4 }, { label = 'Tuner', value = 5 }, { label = 'High end', value = 7 },
}

-- ---- the menus -----------------------------------------------------------------------------------------------------------
-- mod     a tuning part of the vehicle; `mod` is its number: `fivemforge data vehicle-slots`. Only what the vehicle has is shown
-- level   the same, and every step costs once more
-- switch  off or on
-- list    one of the lists above
-- livery  the pictures of the vehicle
-- extra   the parts of the vehicle that can be taken off, one line for each
-- stance  metres or degrees in steps, from `from` to `to`; 0 is the original

---@class Item
---@field key string the name the choice is kept under; for parts one of the names lib.getVehicleProperties uses
---@field label string
---@field kind 'mod'|'level'|'switch'|'list'|'livery'|'extra'|'stance'
---@field price integer
---@field mod integer?
---@field list string?
---@field from number?
---@field to number?
---@field step number?
---@field extra integer?

---@class Menu
---@field id string
---@field label string
---@field icon string
---@field items Item[]

---@type Menu[]
Config.Menus = {
    { id = 'body', label = 'Body', icon = 'car-side', items = {
        { key = 'modSpoilers', label = 'Spoiler', kind = 'mod', mod = 0, price = 1200 },
        { key = 'modFrontBumper', label = 'Front bumper', kind = 'mod', mod = 1, price = 1500 },
        { key = 'modRearBumper', label = 'Rear bumper', kind = 'mod', mod = 2, price = 1500 },
        { key = 'modSideSkirt', label = 'Side skirts', kind = 'mod', mod = 3, price = 1100 },
        { key = 'modExhaust', label = 'Exhaust', kind = 'mod', mod = 4, price = 900 },
        { key = 'modFrame', label = 'Roll cage', kind = 'mod', mod = 5, price = 1300 },
        { key = 'modGrille', label = 'Grille', kind = 'mod', mod = 6, price = 700 },
        { key = 'modHood', label = 'Bonnet', kind = 'mod', mod = 7, price = 1400 },
        { key = 'modFender', label = 'Left wing', kind = 'mod', mod = 8, price = 800 },
        { key = 'modRightFender', label = 'Right wing', kind = 'mod', mod = 9, price = 800 },
        { key = 'modRoof', label = 'Roof', kind = 'mod', mod = 10, price = 1000 },
        { key = 'extra', label = 'Extra', kind = 'extra', price = 250 },
    } },
    { id = 'inside', label = 'Inside', icon = 'chair', items = {
        { key = 'modOrnaments', label = 'Ornament', kind = 'mod', mod = 28, price = 200 },
        { key = 'modDashboard', label = 'Dashboard', kind = 'mod', mod = 29, price = 600 },
        { key = 'modDial', label = 'Dials', kind = 'mod', mod = 30, price = 400 },
        { key = 'modSeats', label = 'Seats', kind = 'mod', mod = 32, price = 900 },
        { key = 'modSteeringWheel', label = 'Steering wheel', kind = 'mod', mod = 33, price = 450 },
        { key = 'interiorColor', label = 'Colour inside', kind = 'list', list = 'Colours', price = 500 },
        { key = 'dashboardColor', label = 'Colour of the dials', kind = 'list', list = 'Colours', price = 300 },
    } },
    { id = 'paint', label = 'Paint', icon = 'spray-can', items = {
        { key = 'color1', label = 'Main colour', kind = 'list', list = 'Colours', price = 800 },
        { key = 'color2', label = 'Second colour', kind = 'list', list = 'Colours', price = 600 },
        { key = 'pearlescentColor', label = 'Pearl effect', kind = 'list', list = 'Colours', price = 700 },
        { key = 'livery', label = 'Livery', kind = 'livery', price = 1500 },
        { key = 'modLivery', label = 'Wrap', kind = 'mod', mod = 48, price = 1500 },
        { key = 'plateIndex', label = 'Number plate', kind = 'list', list = 'Plates', price = 300 },
    } },
    { id = 'light', label = 'Light and glass', icon = 'lightbulb', items = {
        { key = 'neon', label = 'Neon', kind = 'list', list = 'Neon', price = 1800 },
        { key = 'headlights', label = 'Headlights', kind = 'list', list = 'Headlights', price = 900 },
        { key = 'windowTint', label = 'Window tint', kind = 'list', list = 'Tints', price = 600 },
    } },
    { id = 'wheels', label = 'Wheels', icon = 'circle-notch', items = {
        { key = 'wheels', label = 'Kind of rim', kind = 'list', list = 'WheelTypes', price = 100 },
        { key = 'modFrontWheels', label = 'Rim', kind = 'mod', mod = 23, price = 1600 },
        { key = 'wheelColor', label = 'Colour of the rims', kind = 'list', list = 'Colours', price = 400 },
    } },
    { id = 'stance', label = 'Stance', icon = 'arrows-up-down', items = {
        { key = 'height', label = 'Lower', kind = 'stance', from = -0.06, to = 0.06, step = 0.01, price = 700 },
        { key = 'trackFront', label = 'Front wheels out', kind = 'stance', from = -0.08, to = 0.08, step = 0.01, price = 500 },
        { key = 'trackRear', label = 'Rear wheels out', kind = 'stance', from = -0.08, to = 0.08, step = 0.01, price = 500 },
        { key = 'camberFront', label = 'Front wheels tilted', kind = 'stance', from = -0.2, to = 0.2, step = 0.02, price = 500 },
        { key = 'camberRear', label = 'Rear wheels tilted', kind = 'stance', from = -0.2, to = 0.2, step = 0.02, price = 500 },
    } },
    { id = 'engine', label = 'Performance', icon = 'gauge-high', items = {
        { key = 'modEngine', label = 'Engine', kind = 'level', mod = 11, price = 4000 },
        { key = 'modBrakes', label = 'Brakes', kind = 'level', mod = 12, price = 2000 },
        { key = 'modTransmission', label = 'Gearbox', kind = 'level', mod = 13, price = 3000 },
        { key = 'modSuspension', label = 'Suspension', kind = 'level', mod = 15, price = 1000 },
        { key = 'modArmor', label = 'Armour', kind = 'level', mod = 16, price = 5000 },
        { key = 'modTurbo', label = 'Turbo', kind = 'switch', price = 12000 },
    } },
}

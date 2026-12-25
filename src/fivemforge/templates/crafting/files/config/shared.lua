-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Distance = 2.0 -- metres from which a place can be used
Config.MaxBatch = 10 -- how many a player can craft in one go

---@class Ingredient
---@field name string the item name in the inventory
---@field label string
---@field count integer

---@class Spot what players gather
---@field label string
---@field item string
---@field tool string? an item the player must carry; it is not used up
---@field seconds integer
---@field regrow integer seconds until the same place gives something again
---@field blip { sprite: integer, colour: integer, scale: number }?
---@field places vector3[]

---@type table<string, Spot>
Config.Spots = {
    iron = {
        label = 'Iron ore',
        item = 'iron_ore',
        seconds = 6,
        regrow = 120,
        blip = { sprite = 618, colour = 5, scale = 0.7 },
        places = {
            vector3(-593.9, 2076.57, 131.27),
            vector3(-592.11, 2069.46, 131.13),
            vector3(-589.57, 2054.82, 130.27),
        },
    },
}

---@class Recipe
---@field label string
---@field needs Ingredient[]
---@field gives { name: string, count: integer }
---@field seconds integer for one

---@type table<string, Recipe>
Config.Recipes = {
    ironBar = {
        label = 'Iron bar',
        needs = { { name = 'iron_ore', label = 'Iron ore', count = 3 } },
        gives = { name = 'iron_bar', count = 1 },
        seconds = 4,
    },
    crowbar = {
        label = 'Crowbar',
        needs = { { name = 'iron_bar', label = 'Iron bar', count = 2 } },
        gives = { name = 'weapon_crowbar', count = 1 },
        seconds = 10,
    },
}

---@class Bench
---@field label string
---@field coords vector3
---@field recipes string[]
---@field jobs table<string, integer>? only these jobs, on duty and from this grade on
---@field blip { sprite: integer, colour: integer, scale: number }?

---@type table<string, Bench>
Config.Benches = {
    foundry = {
        label = 'Foundry',
        coords = vector3(1112.29, -2009.9, 31.46),
        recipes = { 'ironBar', 'crowbar' },
        blip = { sprite = 436, colour = 5, scale = 0.7 },
    },
}

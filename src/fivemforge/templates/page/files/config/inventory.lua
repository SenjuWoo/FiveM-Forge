-- What exists, how much fits, and where shared boxes stand. The server reads the same file: change it here, never in the page.
Config.Slots = 25 -- the bag of a player
Config.MaxWeight = 30000 -- grams a player can carry
Config.Hotkeys = 5 -- the first slots answer to the number keys 1 to 5 without opening the bag
Config.GiveDistance = 3.0 -- metres to the nearest player

-- icon: a name from web/kit/icons.js (`fivemforge ui icons <word>` finds more). image: a file in web/ or nui://<resource>/<file>, shown instead
-- stack: how many fit into one slot. use = true lets a player use it; what then happens is at the end of client/inventory.lua
---@type table<string, { label: string, weight: integer, stack: integer, icon: string?, image: string?, use: boolean?, text: string? }>
Config.Items = {
    water = { label = 'Water', weight = 500, stack = 10, icon = 'bottle', use = true, text = 'Half a litre, still cold.' },
    sandwich = { label = 'Sandwich', weight = 300, stack = 10, icon = 'cheese', use = true, text = 'Ham, cheese and too much mayonnaise.' },
    coffee = { label = 'Coffee', weight = 250, stack = 5, icon = 'coffee', use = true },
    bandage = { label = 'Bandage', weight = 100, stack = 20, icon = 'bandage', use = true, text = 'Gives back a little health.' },
    phone = { label = 'Phone', weight = 190, stack = 1, icon = 'device-mobile', use = true },
    radio = { label = 'Radio', weight = 400, stack = 1, icon = 'radio', use = true },
    lockpick = { label = 'Lockpick', weight = 50, stack = 5, icon = 'key', use = true },
    toolbox = { label = 'Toolbox', weight = 6500, stack = 1, icon = 'tool', text = 'Heavy. Somebody scratched initials into the lid.' },
    planks = { label = 'Planks', weight = 1500, stack = 20, icon = 'wood' },
    copper = { label = 'Copper wire', weight = 900, stack = 20, icon = 'plug' },
    cash = { label = 'Banknotes', weight = 0, stack = 100000, icon = 'cash' },
}

-- What a new player finds in the bag. Empty it when your server hands out items in another way.
---@type { item: string, count: integer }[]
Config.Start = { { item = 'water', count = 3 }, { item = 'sandwich', count = 2 }, { item = 'bandage', count = 5 }, { item = 'phone', count = 1 } }

-- Boxes everybody can reach. owner = true shows each player only the own things.
---@type table<string, { label: string, coords: vector3, slots: integer, weight: integer, owner: boolean? }>
Config.Stashes = {
    locker = { label = 'Locker', coords = vector3(-1036.6, -2737.8, 20.2), slots = 20, weight = 100000, owner = true },
    crate = { label = 'Crate at the pier', coords = vector3(-1605.0, -1077.7, 13.0), slots = 30, weight = 250000 },
}
Config.StashDistance = 2.0
Config.DropDistance = 2.5 -- metres from which things on the ground can be reached
Config.DropMinutes = 20 -- then the ground is swept

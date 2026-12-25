-- The server charges these prices; the page only shows them.
Config.Distance = 2.0 -- metres around a counter in which it can be used
Config.MarkerDistance = 15.0 -- metres from which the marker is drawn
Config.MaxPerItem = 50 -- of one item in one purchase

---@type { id: string, label: string }[]
Config.Categories = {
    { id = 'food', label = 'Food' },
    { id = 'drinks', label = 'Drinks' },
    { id = 'tools', label = 'Tools' },
}

---@type { item: string, label: string, price: integer, category: string, image: string? }[] image: a file in web/ or nui://<resource>/<file>
Config.Goods = {
--@if framework=qbcore
    { item = 'tosti', label = 'Grilled cheese', price = 6, category = 'food' },
    { item = 'twerks_candy', label = 'Twerks', price = 3, category = 'food' },
    { item = 'snikkel_candy', label = 'Snikkel', price = 3, category = 'food' },
    { item = 'sandwich', label = 'Sandwich', price = 8, category = 'food' },
    { item = 'water_bottle', label = 'Water', price = 2, category = 'drinks' },
    { item = 'kurkakola', label = 'Cola', price = 4, category = 'drinks' },
    { item = 'coffee', label = 'Coffee', price = 5, category = 'drinks' },
    { item = 'bandage', label = 'Bandage', price = 45, category = 'tools' },
    { item = 'lockpick', label = 'Lockpick', price = 120, category = 'tools' },
--@else if framework=esx
    { item = 'bread', label = 'Bread', price = 4, category = 'food' },
    { item = 'water', label = 'Water', price = 2, category = 'drinks' },
    { item = 'bandage', label = 'Bandage', price = 45, category = 'tools' },
    { item = 'medikit', label = 'First aid kit', price = 180, category = 'tools' },
    { item = 'fixkit', label = 'Repair kit', price = 220, category = 'tools' },
    { item = 'radio', label = 'Radio', price = 260, category = 'tools' },
--@else if framework=ox,qbox,own,auto
    { item = 'burger', label = 'Burger', price = 9, category = 'food' },
    { item = 'mustard', label = 'Mustard', price = 3, category = 'food' },
    { item = 'water', label = 'Water', price = 2, category = 'drinks' },
    { item = 'sprunk', label = 'Sprunk', price = 4, category = 'drinks' },
    { item = 'bandage', label = 'Bandage', price = 45, category = 'tools' },
    { item = 'lockpick', label = 'Lockpick', price = 120, category = 'tools' },
    { item = 'phone', label = 'Phone', price = 650, category = 'tools' },
    { item = 'radio', label = 'Radio', price = 260, category = 'tools' },
--@else
    { item = 'bread', label = 'Bread', price = 4, category = 'food' },
    { item = 'burger', label = 'Burger', price = 9, category = 'food' },
    { item = 'sandwich', label = 'Sandwich', price = 8, category = 'food' },
    { item = 'water', label = 'Water', price = 2, category = 'drinks' },
    { item = 'cola', label = 'Cola', price = 4, category = 'drinks' },
    { item = 'coffee', label = 'Coffee', price = 5, category = 'drinks' },
    { item = 'bandage', label = 'Bandage', price = 45, category = 'tools' },
    { item = 'phone', label = 'Phone', price = 650, category = 'tools' },
    { item = 'lockpick', label = 'Lockpick', price = 120, category = 'tools' },
--@end
}

---@type table<string, { label: string, coords: vector3 }>
Config.Shops = {
    strawberry = { label = 'Strawberry Market', coords = vector3(25.7, -1347.3, 29.5) },
    sandy = { label = 'Sandy Shores Market', coords = vector3(1961.5, 3740.7, 32.3) },
}

Config.Blip = { sprite = 52, colour = 2, scale = 0.7 }
Config.MarkerColour = { 0, 105, 76, 150 }

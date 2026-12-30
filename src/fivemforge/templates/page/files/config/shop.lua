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

-- icon: a name from web/kit/icons.js (`fivemforge ui icons <word>` finds more). image: a file in web/ or nui://<resource>/<file>, shown instead of the icon
---@type { item: string, label: string, price: integer, category: string, icon: string?, image: string? }[]
--@if framework=auto
Config.Goods = ({ -- the items each inventory knows from the start
    ox = {
        { item = 'burger', label = 'Burger', price = 9, category = 'food', icon = 'burger' },
        { item = 'mustard', label = 'Mustard', price = 3, category = 'food', icon = 'bottle' },
        { item = 'water', label = 'Water', price = 2, category = 'drinks', icon = 'bottle' },
        { item = 'sprunk', label = 'Sprunk', price = 4, category = 'drinks', icon = 'glass' },
        { item = 'bandage', label = 'Bandage', price = 45, category = 'tools', icon = 'bandage' },
        { item = 'lockpick', label = 'Lockpick', price = 120, category = 'tools', icon = 'key' },
        { item = 'phone', label = 'Phone', price = 650, category = 'tools', icon = 'device-mobile' },
        { item = 'radio', label = 'Radio', price = 260, category = 'tools', icon = 'radio' },
    },
    esx = {
        { item = 'bread', label = 'Bread', price = 4, category = 'food', icon = 'bread' },
        { item = 'water', label = 'Water', price = 2, category = 'drinks', icon = 'bottle' },
        { item = 'bandage', label = 'Bandage', price = 45, category = 'tools', icon = 'bandage' },
        { item = 'medikit', label = 'First aid kit', price = 180, category = 'tools', icon = 'first-aid-kit' },
        { item = 'fixkit', label = 'Repair kit', price = 220, category = 'tools', icon = 'tool' },
        { item = 'radio', label = 'Radio', price = 260, category = 'tools', icon = 'radio' },
    },
    qbcore = {
        { item = 'tosti', label = 'Grilled cheese', price = 6, category = 'food', icon = 'cheese' },
        { item = 'twerks_candy', label = 'Twerks', price = 3, category = 'food', icon = 'candy' },
        { item = 'snikkel_candy', label = 'Snikkel', price = 3, category = 'food', icon = 'candy' },
        { item = 'sandwich', label = 'Sandwich', price = 8, category = 'food', icon = 'cheese' },
        { item = 'water_bottle', label = 'Water', price = 2, category = 'drinks', icon = 'bottle' },
        { item = 'kurkakola', label = 'Cola', price = 4, category = 'drinks', icon = 'cup' },
        { item = 'coffee', label = 'Coffee', price = 5, category = 'drinks', icon = 'coffee' },
        { item = 'bandage', label = 'Bandage', price = 45, category = 'tools', icon = 'bandage' },
        { item = 'lockpick', label = 'Lockpick', price = 120, category = 'tools', icon = 'key' },
    },
})[GetResourceState('ox_inventory') ~= 'missing' and 'ox' or GetResourceState('es_extended') ~= 'missing' and 'esx' or 'qbcore']
--@else
Config.Goods = {
--@if framework=qbcore
    { item = 'tosti', label = 'Grilled cheese', price = 6, category = 'food', icon = 'cheese' },
    { item = 'twerks_candy', label = 'Twerks', price = 3, category = 'food', icon = 'candy' },
    { item = 'snikkel_candy', label = 'Snikkel', price = 3, category = 'food', icon = 'candy' },
    { item = 'sandwich', label = 'Sandwich', price = 8, category = 'food', icon = 'cheese' },
    { item = 'water_bottle', label = 'Water', price = 2, category = 'drinks', icon = 'bottle' },
    { item = 'kurkakola', label = 'Cola', price = 4, category = 'drinks', icon = 'cup' },
    { item = 'coffee', label = 'Coffee', price = 5, category = 'drinks', icon = 'coffee' },
    { item = 'bandage', label = 'Bandage', price = 45, category = 'tools', icon = 'bandage' },
    { item = 'lockpick', label = 'Lockpick', price = 120, category = 'tools', icon = 'key' },
--@else if framework=esx
    { item = 'bread', label = 'Bread', price = 4, category = 'food', icon = 'bread' },
    { item = 'water', label = 'Water', price = 2, category = 'drinks', icon = 'bottle' },
    { item = 'bandage', label = 'Bandage', price = 45, category = 'tools', icon = 'bandage' },
    { item = 'medikit', label = 'First aid kit', price = 180, category = 'tools', icon = 'first-aid-kit' },
    { item = 'fixkit', label = 'Repair kit', price = 220, category = 'tools', icon = 'tool' },
    { item = 'radio', label = 'Radio', price = 260, category = 'tools', icon = 'radio' },
--@else if framework=ox,qbox,own
    { item = 'burger', label = 'Burger', price = 9, category = 'food', icon = 'burger' },
    { item = 'mustard', label = 'Mustard', price = 3, category = 'food', icon = 'bottle' },
    { item = 'water', label = 'Water', price = 2, category = 'drinks', icon = 'bottle' },
    { item = 'sprunk', label = 'Sprunk', price = 4, category = 'drinks', icon = 'glass' },
    { item = 'bandage', label = 'Bandage', price = 45, category = 'tools', icon = 'bandage' },
    { item = 'lockpick', label = 'Lockpick', price = 120, category = 'tools', icon = 'key' },
    { item = 'phone', label = 'Phone', price = 650, category = 'tools', icon = 'device-mobile' },
    { item = 'radio', label = 'Radio', price = 260, category = 'tools', icon = 'radio' },
--@else
    { item = 'bread', label = 'Bread', price = 4, category = 'food', icon = 'bread' },
    { item = 'burger', label = 'Burger', price = 9, category = 'food', icon = 'burger' },
    { item = 'sandwich', label = 'Sandwich', price = 8, category = 'food', icon = 'cheese' },
    { item = 'water', label = 'Water', price = 2, category = 'drinks', icon = 'bottle' },
    { item = 'cola', label = 'Cola', price = 4, category = 'drinks', icon = 'cup' },
    { item = 'coffee', label = 'Coffee', price = 5, category = 'drinks', icon = 'coffee' },
    { item = 'bandage', label = 'Bandage', price = 45, category = 'tools', icon = 'bandage' },
    { item = 'phone', label = 'Phone', price = 650, category = 'tools', icon = 'device-mobile' },
    { item = 'lockpick', label = 'Lockpick', price = 120, category = 'tools', icon = 'key' },
--@end
}
--@end

---@type table<string, { label: string, coords: vector3 }>
Config.Shops = {
    strawberry = { label = 'Strawberry Market', coords = vector3(25.7, -1347.3, 29.5) },
    sandy = { label = 'Sandy Shores Market', coords = vector3(1961.5, 3740.7, 32.3) },
}

Config.Blip = { sprite = 52, colour = 2, scale = 0.7 }
Config.MarkerColour = { 0, 105, 76, 150 }

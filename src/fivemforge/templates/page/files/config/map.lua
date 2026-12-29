-- The map in the page. Without web/map.webp it is a drawing of the coast; `fivemforge ui map --into <this folder>` takes the
-- real picture out of your own game. That picture belongs to the game: keep it on your server, do not publish it.
Config.Categories = {
    { id = 'service', label = 'Services', icon = 'shield', colour = '#4c9ffe' },
    { id = 'shop', label = 'Shops', icon = 'shopping-bag', colour = '#45b872' },
    { id = 'work', label = 'Work', icon = 'briefcase', colour = '#f5a524' },
    { id = 'fun', label = 'Leisure', icon = 'beach', colour = '#e36bb0' },
}

---@type { label: string, text: string?, category: string, coords: vector2 }[]
Config.Places = {
    { label = 'Mission Row Police Station', text = 'Open around the clock', category = 'service', coords = vector2(425.1, -979.5) },
    { label = 'Pillbox Hill Medical Center', text = 'Emergency room', category = 'service', coords = vector2(298.6, -584.4) },
    { label = 'City Hall', text = 'Papers, licences, taxes', category = 'service', coords = vector2(-545.0, -204.0) },
    { label = 'Sandy Shores Sheriff', category = 'service', coords = vector2(1853.2, 3686.6) },
    { label = 'Strawberry Market', category = 'shop', coords = vector2(25.7, -1347.3) },
    { label = 'Los Santos Customs', text = 'Repairs and paint', category = 'shop', coords = vector2(-337.4, -136.9) },
    { label = 'Paleto Bay Market', category = 'shop', coords = vector2(161.4, 6640.0) },
    { label = 'Docks', text = 'Load and unload ships', category = 'work', coords = vector2(1010.0, -3100.0) },
    { label = 'Quarry', category = 'work', coords = vector2(2950.0, 2790.0) },
    { label = 'Los Santos Airport', category = 'work', coords = vector2(-1037.7, -2737.9) },
    { label = 'Del Perro Pier', text = 'Ferris wheel and hot dogs', category = 'fun', coords = vector2(-1605.0, -1077.7) },
    { label = 'Vinewood Bowl', category = 'fun', coords = vector2(686.2, 577.9) },
    { label = 'Mount Chiliad', text = 'Take a jacket', category = 'fun', coords = vector2(501.7, 5593.9) },
}
Config.ShowPlayer = true -- where the player stands; it moves while the map is open

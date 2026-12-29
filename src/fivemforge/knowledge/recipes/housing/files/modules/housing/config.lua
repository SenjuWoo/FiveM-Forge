Config = Config or {}

Config.Housing = {
    blip = { sprite = 40, colour = 2 },
    -- Insides that belong to the game. door: where people stand when they come in.
    insides = {
        small = { door = vector4(266.0, -1007.3, -101.0, 357.0), stash = vector3(265.9, -999.4, -99.0) },
        middle = { door = vector4(346.5, -1012.9, -99.2, 357.0), stash = vector3(351.2, -999.0, -99.2) },
    },
    -- door: outside. price: for the bank account.
    homes = {
        { id = 'davis', label = 'Davis, small house', door = vector3(179.29, -1923.98, 21.37), inside = 'small', price = 45000 },
        { id = 'strawberry', label = 'Strawberry, flat', door = vector3(-64.58, -1449.61, 32.52), inside = 'small', price = 60000 },
        { id = 'mirror', label = 'Mirror Park, house', door = vector3(1240.51, -601.62, 69.78), inside = 'middle', price = 180000 },
    },
}

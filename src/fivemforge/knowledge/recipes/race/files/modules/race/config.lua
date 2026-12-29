Config = Config or {}

-- Tracks. The first point is the start line; with laps = 1 the last point is the finish, with more laps it is the first one again.
-- /drawtrack at the wheel: press the key at every point, then /drawtrack again; the points are printed in the console (F8).
Config.Race = {
    draw = 'drawtrack',
    radius = 14.0, -- metres around a point
    blip = { sprite = 315, colour = 5 },
    tracks = {
        {
            id = 'harbour',
            label = 'Harbour ring',
            laps = 2,
            points = {
                vector3(792.0, -2980.0, 5.9),
                vector3(792.0, -3190.0, 5.9),
                vector3(1010.0, -3190.0, 5.9),
                vector3(1010.0, -2980.0, 5.9),
            },
        },
    },
}

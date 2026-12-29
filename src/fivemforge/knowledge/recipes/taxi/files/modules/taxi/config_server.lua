-- Only the server reads this file.
Config = Config or {}

Config.Taxi = {
    model = 'taxi',
    car = vector4(909.5, -177.35, 74.2, 238.5), -- where the cab stands
    rides = { 2, 4 }, -- fewest and most customers of one round
    fare = { start = 20, km = 60 }, -- in dollars; a kilometre in a straight line
    seconds = 1800, -- for the whole round
    deposit = { cash = 100 },
    bonus = { cash = 80 }, -- when the cab is back
    people = { 'a_f_m_bevhills_01', 'a_m_m_business_01', 'a_f_y_hipster_01', 'a_m_y_hipster_01', 'a_m_m_skater_01' },
    -- Where people wait and where they want to go: the pavement beside a road.
    places = {
        vector4(257.61, -380.57, 44.71, 340.5),
        vector4(-48.58, -790.12, 44.22, 340.5),
        vector4(240.06, -862.77, 29.73, 341.5),
        vector4(826.0, -1885.26, 29.32, 81.5),
        vector4(350.84, -1974.13, 24.52, 318.5),
        vector4(-229.11, -2043.16, 27.75, 233.5),
        vector4(-1053.23, -2716.2, 13.75, 329.5),
        vector4(-774.04, -1277.25, 5.15, 171.5),
        vector4(-1184.3, -1304.16, 5.24, 293.5),
        vector4(-1321.28, -833.8, 16.95, 140.5),
    },
}

-- Only the server reads this file.
Config.Delivery.model = 'boxville2'
Config.Delivery.parcels = { 3, 6 } -- fewest and most for one round
Config.Delivery.seconds = 1800 -- for the whole round
Config.Delivery.deposit = { cash = 100 }
Config.Delivery.parcel = { cash = { 60, 90 } } -- for each one
Config.Delivery.bonus = { cash = 100 } -- when the van is back

Config.Delivery.doors = {
    vector3(179.29, -1923.98, 21.37),
    vector3(-64.58, -1449.61, 32.52),
    vector3(-138.22, -1470.78, 36.99),
    vector3(1193.67, -1656.54, 43.03),
    vector3(1240.51, -601.62, 69.78),
    vector3(1098.57, -464.54, 67.32),
    vector3(-1134.11, -1050.19, 2.15),
    vector3(-884.14, -1072.51, 2.53),
    vector3(-102.84, -11.91, 70.52),
    vector3(-332.97, 57.08, 54.43),
}

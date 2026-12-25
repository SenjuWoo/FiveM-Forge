-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Distance = 2.0 -- metres from which the depot and a stop can be used

Config.Depot = {
    label = 'Parcel Depot',
    coords = vector4(153.68, -3211.88, 5.91, 274.5),
    ped = 's_m_m_dockwork_01',
    blip = { sprite = 478, colour = 5, scale = 0.8 },
}

Config.Deposit = 250 -- paid from the bank, returned with the van

---@type vector3[] doors parcels go to
Config.Stops = {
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

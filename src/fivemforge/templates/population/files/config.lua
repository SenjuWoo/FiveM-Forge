-- What the world leaves out. It needs no file of the game and changes with a restart of this resource.
Config = {}

-- Models that never come by themselves. Scripts can still create them.
Config.vehicles = { 'police', 'police2', 'police3', 'policet', 'sheriff', 'sheriff2' }
Config.peds = { 's_m_y_cop_01', 's_f_y_cop_01', 's_m_y_sheriff_01', 's_f_y_sheriff_01' }

-- Things people and cars do by themselves. All names: fivemforge data scenarios
Config.scenarios = { 'WORLD_VEHICLE_POLICE_CAR', 'WORLD_VEHICLE_POLICE_BIKE', 'WORLD_VEHICLE_POLICE_NEXT_TO_CAR' }

-- Boxes without parked cars, from the lowest to the highest corner.
Config.noParking = {
    { from = vector3(190.0, -830.0, 25.0), to = vector3(260.0, -755.0, 40.0) }, -- the car park at Legion Square, free for a garage
}

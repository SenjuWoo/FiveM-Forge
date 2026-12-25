-- Read by the server and by every client: nothing secret in here.
Config = {}

Config.Distance = 2.0 -- metres from which the contact can be spoken to
Config.Contact = {
    model = 's_m_m_dockwork_01',
    coords = vector4(2403.51, 3127.95, 48.15, 270.0),
    scenario = 'WORLD_HUMAN_CLIPBOARD',
}
Config.DropOff = vector3(2351.5, 3132.96, 48.2)

---@type { label: string, coords: vector3 }[] where a truck may stand; the exact spot and the guards are in config/server.lua
Config.Sites = {
    { label = 'Los Santos airport, hangar', coords = vector3(-998.37, -2985.01, 13.95) },
    { label = 'Los Santos airport, air depot', coords = vector3(-1270.01, -3377.53, 14.33) },
    { label = 'Sandy Shores hangar', coords = vector3(1742.83, 3266.83, 41.24) },
}

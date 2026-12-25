-- Read by the server and by every client: nothing secret in here. The outfits are in data/outfits.json, which only the server reads.
Config = {}

---Where uniforms are put on: one entry per locker. The job must exist in your framework.
---@type { job: string, coords: vector3 }[]
Config.Lockers = {
    { job = '{{job}}', coords = vector3(452.6, -992.8, 30.6) },
}

Config.Distance = 2.0 -- metres from which a locker can be used

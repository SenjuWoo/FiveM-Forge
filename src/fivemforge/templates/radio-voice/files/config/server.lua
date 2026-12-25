-- Loaded on the server only: players never see these values.

---Channels for jobs, with the lowest grade that may use them. Only on duty.
---@type table<integer, { label: string, jobs: table<string, integer> }>
Config.Channels = {
    [1] = { label = 'Police', jobs = { police = 0 } },
    [2] = { label = 'Police command', jobs = { police = 3 } },
    [3] = { label = 'Ambulance', jobs = { ambulance = 0 } },
    [4] = { label = 'All emergency services', jobs = { police = 0, ambulance = 0 } },
}

Config.Open = { first = 10, last = 99 } -- channels for everybody with a radio

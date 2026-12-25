-- Loaded on the server only: players never see these values.
Config.Job = nil -- for example 'trucker': only this job, on duty; nil lets everybody work here
Config.Vehicle = { model = `boxville2`, type = 'automobile' }
Config.Spawns = { vector4(141.12, -3204.31, 5.85, 267.5) } -- the first free one is used

Config.StopsPerTour = 5
Config.Pay = { base = 60, perKilometre = 45 } -- for one stop, to the bank
Config.FastestSpeed = 55.0 -- metres per second; whoever is faster than this did not drive
Config.VanDistance = 60.0 -- how near the van has to be at a stop and at the depot

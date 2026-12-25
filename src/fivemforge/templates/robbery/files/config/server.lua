-- Loaded on the server only: players never see these values.
Config.PoliceJobs = { police = true }
Config.MinPolice = 2 -- on duty, or nobody can start a robbery

Config.PlaceCooldown = 60 -- minutes until the same place can be robbed again
Config.GlobalCooldown = 10 -- minutes between two robberies anywhere

Config.NeedsWeapon = true
Config.StayWithin = 12.0 -- metres; whoever goes farther away gives up
Config.Reward = { account = 'cash', min = 400, max = 1200 }

Config.StartMoney = { cash = 500, bank = 2500 } -- every character has these accounts, one per key
Config.FirstSpawn = vec4(222.2, -864.0, 30.3, 1.0)
Config.SaveMinutes = 5
Config.AdminGroup = 'group.admin' -- the principal in server.cfg that may use the commands

-- Values from 0 to 100. A new character starts with `start` and loses `perMinute` while it is in the game.
Config.Statuses = {
    hunger = { start = 100, perMinute = 0.5 },
    thirst = { start = 100, perMinute = 0.8 },
}

-- Metadata that every client may read in the player's state bag. All other metadata stays on the server.
Config.PublicMetadata = { dead = true, cuffed = true }

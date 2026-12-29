Config = Config or {}

-- Only the server reads this file. The rights: players goto bring heal freeze money item kick ban reports announce
-- `add_ace group.admin {{name}}.admin allow` gives all of them, `add_ace group.mod {{name}}.admin.kick allow` one.
Config.Admin = {
    command = 'staff',
    report = 'report', -- what a player types to call the team; false: off
    mostMoney = 100000, -- in one go
    mostItems = 100,
}

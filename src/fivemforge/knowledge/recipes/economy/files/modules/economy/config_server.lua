-- Only the server reads this file.
Config = Config or {}

-- As it is, this module only counts. Look at /economy for a week before you change something.
Config.Economy = {
    command = 'economy', -- for admins: add_ace group.admin command.economy allow
    tax = 0, -- percent of everything that is paid out; it goes into the tax pot
    untaxed = { daily = true }, -- what is paid out in full
    hourly = { -- the most one person gets in an hour, by activity; for example: fishing = 5000
    },
    days = 30, -- how long the book keeps a day
}

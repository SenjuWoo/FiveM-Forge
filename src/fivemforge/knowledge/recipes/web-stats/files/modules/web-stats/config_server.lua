-- Only the server reads this file.
Config = Config or {}

Config.WebStats = {
    path = '/stats',
    days = 14, -- how long a day is kept
    jobs = { 'police', 'ambulance', 'mechanic' }, -- how many are on duty
    fresh = 5, -- seconds an answer is used again
}

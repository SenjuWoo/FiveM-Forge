-- Only the server reads this file.
Config.Scoreboard.names = 'id' -- what a player reads about others: 'id', 'character' (name and id) or 'none' (no list)

Config.Scoreboard.services = {
    { label = 'scoreboard_police', jobs = { 'police', 'sheriff' } },
    { label = 'scoreboard_medics', jobs = { 'ambulance' } },
    { label = 'scoreboard_mechanics', jobs = { 'mechanic' } },
}
Config.Scoreboard.exact = true -- false: only whether somebody is there, not how many

-- What is possible now, with the same words as every other condition (modules/conditions).
Config.Scoreboard.possible = {
    { label = 'scoreboard_robbery', needs = { onDuty = { police = 2 } } },
}

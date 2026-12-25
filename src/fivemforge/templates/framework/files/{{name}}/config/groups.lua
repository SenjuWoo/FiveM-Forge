--[[
    Jobs and gangs. A character may be in several groups and is active in at most one of each type.
    Grades count from 1. A grade also has the permissions of the grades below it.
    A resource can bring its own group with exports.{{name}}:registerGroup(name, definition).
    Staff rights do not belong here: give them to players in server.cfg.
]]
Config.Groups = {
    police = {
        label = 'Police',
        type = 'job',
        account = true, -- the group has a bank account of its own
        grades = {
            { label = 'Cadet' },
            { label = 'Officer' },
            { label = 'Sergeant', permissions = { 'invite' } },
            { label = 'Chief', permissions = { 'promote', 'withdraw' } },
        },
    },
    ambulance = {
        label = 'Ambulance',
        type = 'job',
        account = true,
        grades = {
            { label = 'Trainee' },
            { label = 'Paramedic' },
            { label = 'Chief', permissions = { 'invite', 'promote', 'withdraw' } },
        },
    },
}

Config = {}

Config.Contact = 'our Discord' -- whom a refused player should ask; a link works too
Config.StaffGroup = 'group.admin' -- may use the commands

-- What everybody needs besides the Rockstar licence: 'fivem' is a signed-in Cfx.re account, 'discord' needs the app
-- running, 'steam' a Steam account that is linked to the Cfx.re account.
Config.Require = {}

Config.Name = {
    Min = 2, -- letters
    Max = 32,
    Blocked = { 'admin', 'moderator', 'staff' }, -- lower case; only people with the ACE {{name}}.staff may have these in their name
}

Config.TokenMatches = 2 -- a banned PC is recognised when this many of its hardware tokens are the same
--@if access=discord

Config.Discord = {
    Roles = { '000000000000000000' }, -- one of these roles is enough; right click on a role in Discord, Copy Role ID
    Trust = 72, -- hours a role still counts after it was last seen, for the time Discord does not answer
}
--@end
--@if rules=yes

Config.Rules = {
    Version = 1, -- raise it after a change: everybody is asked again
    Title = 'Rules of this server',
    Lines = {
        'Play your character, not yourself.',
        'What you hear on Discord your character does not know.',
        'No fighting and no robberies in hospitals.',
    },
}
--@end
--@if queue=yes

Config.Queue = {
    Reserved = 2, -- slots of sv_maxClients that only ranks with `reserved` may take
    Returning = 300, -- seconds in which somebody who lost the connection comes back in front of everybody without a rank
    Download = 600, -- seconds a slot is kept for somebody who was let in and is still loading
    -- The rank with the most points counts; more points stand in front. An ACE is given with: add_ace group.vip {{name}}.vip allow
    Ranks = {
        { ace = '{{name}}.staff', points = 100, reserved = true },
        { ace = '{{name}}.vip', points = 10 },
--@if access=discord
        { role = '000000000000000000', points = 10 }, -- a role on your Discord, for example the one of server boosters
--@end
    },
}
--@end

-- The page has no other way to know who is coming: it runs before any script does.
AddEventHandler('playerConnecting', function(name, _, deferrals)
    deferrals.handover({ name = name, online = #GetPlayers(), slots = GetConvarInt('sv_maxclients', 48) })
end)

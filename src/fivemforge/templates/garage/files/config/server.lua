-- Loaded on the server only: players never see these values.
Config.Shared = true -- true: every garage offers every vehicle; false: a vehicle waits where it was parked
--@if framework=own
Config.RecoverPrice = 500 -- for a vehicle that vanished from the world; a restart of the server brings all back for free
--@else
Config.RecoverPrice = 500 -- for a vehicle that is out but no longer exists, for example after a crash
--@end
--@if framework=own
Config.Impound = 'impound' -- vehicles under this garage name are shown, but nobody can take them: for a police or tow script
--@else
Config.ReturnOnStart = true -- after a server restart, vehicles that were out are back in their garage
--@end

-- Read by the server only.

Config.LastPlace = true -- offer the place where the character was last

--@if framework=standalone
-- Where a character can begin. With only one place to go, nobody is asked.
---@type { Key: string, Label: string, At: vector4 }[]
--@else
-- Where a character can begin. With only one place to go, nobody is asked. A place with a Job is for people with that job.
---@type { Key: string, Label: string, At: vector4, Job: string? }[]
--@end
Config.Spawns = {
    { Key = 'square', Label = 'Legion Square', At = vec4(222.2, -864.0, 30.3, 1.0) },
    { Key = 'airport', Label = 'Los Santos Airport', At = vec4(-1035.71, -2731.87, 12.86, 0.0) },
    { Key = 'sandy', Label = 'Sandy Shores', At = vec4(1839.4, 3672.7, 34.3, 210.0) },
--@if framework!=standalone
    { Key = 'hospital', Label = 'Central Los Santos hospital', At = vec4(340.5, -1396.8, 32.5, 50.0), Job = 'ambulance' },
--@end
}

-- Who may go back to the selection with /relog. Without a Group everybody may, also to run from a fight.
Config.Relog = { Group = 'group.admin', Help = 'Back to the character selection' }

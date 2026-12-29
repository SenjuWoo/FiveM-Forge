Config.Title = 'City Online' -- also changed while the server runs: exports['{{name}}']:title('Round 3')
Config.Refresh = 5 -- seconds between two updates while a player looks at the board
Config.Rows = 14 -- players on one page; more pages turn by themselves

-- `id` is what the server fills in: id, name and ping are always there, everything else comes from
--   exports['{{name}}']:set(src, 'kills', 12)
-- sort = true orders the board by this column, the highest value first.
---@type { id: string, label: string, right: boolean?, sort: boolean? }[]
Config.Columns = {
    { id = 'id', label = 'ID' },
    { id = 'name', label = 'Name' },
--@if framework!=standalone
    { id = 'job', label = 'Job' },
--@end
    -- { id = 'kills', label = 'Kills', right = true, sort = true },
    { id = 'ping', label = 'Ping', right = true },
}

--@if framework=standalone
-- Tiles above the list. The server sets the number: exports['{{name}}']:tile('police', 3)
---@type { id: string, label: string, icon: string }[]
Config.Tiles = {
    { id = 'police', label = 'Police', icon = 'shield' },
    { id = 'medics', label = 'Medics', icon = 'ambulance' },
    { id = 'mechanics', label = 'Mechanics', icon = 'tool' },
}
--@else
-- Tiles above the list: who of these jobs is on duty. `jobs` are the names your framework uses.
---@type { id: string, label: string, icon: string, jobs: string[] }[]
Config.Tiles = {
    { id = 'police', label = 'Police', icon = 'shield', jobs = { 'police', 'sheriff' } },
    { id = 'medics', label = 'Medics', icon = 'ambulance', jobs = { 'ambulance' } },
    { id = 'mechanics', label = 'Mechanics', icon = 'tool', jobs = { 'mechanic' } },
}
--@end

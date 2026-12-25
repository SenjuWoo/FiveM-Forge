-- Read by the server and by every client: nothing secret in here.
Config = {}
--@if ui!=ox

Config.Locale = 'en' -- a file in locales/
--@end

Config.Distance = 2.0 -- metres around a point in which it can be used

---@type table<string, { label: string, coords: vector3 }>
Config.Points = {
    airport = { label = 'Airport depot', coords = vector3(-1037.7, -2737.9, 20.2) },
--@if example=full
    sandy = { label = 'Sandy Shores depot', coords = vector3(1961.5, 3740.0, 32.3) },
    beach = { label = 'Chumash depot', coords = vector3(-3038.7, 585.9, 7.9) },
--@end
}

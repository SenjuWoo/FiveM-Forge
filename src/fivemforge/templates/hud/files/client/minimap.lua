-- Where the game draws the minimap. The page puts the bars on top of it.
Minimap = {}

-- Size and place of the map in the game's own layout file, as parts of a 16:9 screen, counted from the bottom left.
local LEFT, BOTTOM, WIDTH, HEIGHT = -0.0045, 0.002, 0.150, 0.188888
local GAME_PARTS = { 7, 9 } -- area name, street name

local movie = Config.HideGameBars and RequestScaleformMovie('minimap')
local box ---@type table|false
local signature

---@return { x: number, y: number, w: number, h: number }|false box in parts of the screen; false while there is no small map
function Minimap.box()
    local aspect, safe = GetAspectRatio(false), GetSafeZoneSize()
    local now = ('%.3f %.3f %s %s'):format(aspect, safe, IsBigmapActive(), IsRadarHidden())
    if now == signature then return box end
    signature = now

    box = false
    if not IsBigmapActive() and not IsRadarHidden() then
        SetScriptGfxAlign(string.byte('L'), string.byte('B'))
        local x, y = GetScriptGfxPosition(LEFT, BOTTOM - HEIGHT)
        ResetScriptGfxAlign()
        box = { x = x, y = y, w = WIDTH * math.min(1.0, 16 / 9 / aspect), h = HEIGHT }
    end
    return box
end

---@param inVehicle boolean
function Minimap.update(inVehicle)
    if Config.Map ~= 'always' then DisplayRadar(Config.Map == 'vehicle' and inVehicle) end

    -- The game builds the bars again with every new map, so this is repeated.
    if movie and HasScaleformMovieLoaded(movie) and BeginScaleformMovieMethod(movie, 'SETUP_HEALTH_ARMOUR') then
        ScaleformMovieMethodAddParamInt(3)
        EndScaleformMovieMethod()
    end
end

if Config.HideGameBars then
    for _, part in ipairs(GAME_PARTS) do SetHudComponentPosition(part, 999999.0, 999999.0) end
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    if movie then
        for _, part in ipairs(GAME_PARTS) do ResetHudComponentValues(part) end
        SetScaleformMovieAsNoLongerNeeded(movie)
    end
    if Config.Map ~= 'always' then DisplayRadar(true) end
end)

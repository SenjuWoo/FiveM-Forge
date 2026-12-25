-- From the third zoom level on the game swaps the picture of the pause menu for a drawn map, and what was painted on it is gone.
-- Zero tiles at every level keep the picture.
local LEVELS <const> = 5

for level = 0, LEVELS - 1 do
    local found, scale, zoomSpeed, scrollSpeed = GetMapZoomDataLevel(level)
    if found then SetMapZoomDataLevel(level, scale, zoomSpeed, scrollSpeed, 0.0, 0.0) end
end

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for level = 0, LEVELS - 1 do ResetMapZoomDataLevel(level) end
end)

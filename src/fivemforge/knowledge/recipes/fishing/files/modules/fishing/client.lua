local REACH <const> = { 3.0, 6.0, 9.0 } -- metres in front of the player where water is looked for

---@return boolean
local function atWater()
    local ped = PlayerPedId()
    for _, distance in ipairs(REACH) do
        local from = GetOffsetFromEntityInWorldCoords(ped, 0.0, distance, 0.0)
        if TestProbeAgainstWater(from.x, from.y, from.z + 1.0, from.x, from.y, from.z - 12.0) then return true end
    end
    return false
end

local function fish()
    if IsPedInAnyVehicle(PlayerPedId(), false) or lib.progressActive() then return end
    if not atWater() then return lib.notify({ description = locale('fishing_no_water'), type = 'inform' }) end
    TriggerServerEvent('{{name}}:fish')
end

RegisterNetEvent('{{name}}:fishHere', fish)
RegisterCommand(Config.Fishing.command, fish, false)

for _, place in ipairs(Config.Fishing.places) do
    World.blip({ coords = place.coords, sprite = Config.Fishing.blip.sprite, colour = Config.Fishing.blip.colour, scale = 0.8, label = locale(place.label) })
end

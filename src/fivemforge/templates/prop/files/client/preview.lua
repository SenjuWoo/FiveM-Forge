-- A look at the prop in the game: only this client sees it.
local EVENT <const> = '{{name}}:preview'
local shown

local function hide()
    if shown and DoesEntityExist(shown) then DeleteEntity(shown) end
    shown = nil
end

---@param name string
local function show(name)
    local model = joaat(name)
    if not IsModelInCdimage(model) then
        print(('%s is not in the game: is its ytyp requested in fxmanifest.lua, and is the file in stream/?'):format(name))
        return
    end

    RequestModel(model)
    local limit = GetGameTimer() + 5000
    while not HasModelLoaded(model) do
        if GetGameTimer() > limit then
            print(('%s did not load within 5 seconds'):format(name))
            return
        end
        Wait(0)
    end

    local ped = PlayerPedId()
    local low, high = GetModelDimensions(model)
    local spot = GetOffsetFromEntityInWorldCoords(ped, 0.0, 1.0 + (high.y - low.y) / 2, 0.0)
    shown = CreateObjectNoOffset(model, spot.x, spot.y, spot.z, false, false, false)
    SetEntityHeading(shown, GetEntityHeading(ped))
    PlaceObjectOnGroundProperly(shown)
    FreezeEntityPosition(shown, true)
    SetModelAsNoLongerNeeded(model)
    print(('%s: %.2f x %.2f x %.2f m'):format(name, high.x - low.x, high.y - low.y, high.z - low.z))
end

RegisterNetEvent(EVENT, function(name)
    local again = shown ~= nil
    hide()
    if not again then show(name) end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == GetCurrentResourceName() then hide() end
end)

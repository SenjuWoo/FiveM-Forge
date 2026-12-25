---Switches off what config.lua names, or gives it back.
---@param off boolean
local function apply(off)
    for _, model in ipairs(Config.vehicles) do
        SetVehicleModelIsSuppressed(joaat(model), off)
    end
    for _, model in ipairs(Config.peds) do
        SetPedModelIsSuppressed(joaat(model), off)
    end
    for _, scenario in ipairs(Config.scenarios) do
        SetScenarioTypeEnabled(scenario, not off)
    end
    for _, box in ipairs(Config.noParking) do
        SetAllVehicleGeneratorsActiveInArea(box.from.x, box.from.y, box.from.z, box.to.x, box.to.y, box.to.z, not off, false)
    end
end

CreateThread(function()
    apply(true)
end)

AddEventHandler('onResourceStop', function(name)
    if name == GetCurrentResourceName() then
        apply(false)
    end
end)

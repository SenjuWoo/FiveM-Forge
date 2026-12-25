-- Body and clothes are the business of the appearance resource; this file only calls it.
Look = {}

---Puts a look on the player. The model has to be loaded.
---@param model integer
---@param look table?
function Look.wear(model, look)
    SetPlayerModel(PlayerId(), model)
    SetModelAsNoLongerNeeded(model)

    local ped = PlayerPedId()
    SetPedDefaultComponentVariation(ped)
    if not look then return end
--@if framework=standalone
    if GetResourceState(Config.Editor) == 'started' then exports[Config.Editor]:setPedAppearance(ped, look) end
--@else if framework=qbcore
    TriggerEvent('qb-clothing:client:loadPlayerClothing', look, ped) -- qb-clothing and illenium-appearance listen to it
--@else
    if GetResourceState('illenium-appearance') == 'started' then exports['illenium-appearance']:setPedAppearance(ped, look) end
--@end
end

--@if framework=standalone
---Opens the editor for a new character and waits until the player is done.
---@return table? look nil when there is no editor, or when it stopped
function Look.create()
    if GetResourceState(Config.Editor) ~= 'started' then return nil end

    local done = promise.new()
    local stopped = AddEventHandler('onClientResourceStop', function(resource)
        if resource == Config.Editor then done:resolve(false) end
    end)
    exports[Config.Editor]:startPlayerCustomization(function(look) done:resolve(look or false) end, {
        headBlend = true,
        faceFeatures = true,
        headOverlays = true,
        components = true,
        props = true,
        tattoos = true,
        enableExit = false,
    })
    local look = Citizen.Await(done)
    RemoveEventHandler(stopped)
    return look or nil
end
--@else
---Opens the editor for a character without a saved look. The appearance resource saves it.
function Look.create()
    TriggerEvent('qb-clothes:client:CreateFirstCharacter')
end
--@end

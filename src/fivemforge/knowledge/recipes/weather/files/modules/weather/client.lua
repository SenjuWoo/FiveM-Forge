local KEY <const> = '{{ident}}_weather'
local CHANGE <const> = 45.0 -- seconds from one kind to the next

---@param state { kind: string, wind: number, dark: boolean }?
---@param quick boolean?
local function follow(state, quick)
    if not state then return end
    ClearOverrideWeather()
    ClearWeatherTypePersist()
    if quick then
        SetWeatherTypeNowPersist(state.kind)
    else
        SetWeatherTypeOvertimePersist(state.kind, CHANGE)
    end
    SetWind(state.wind > 0 and 1.0 or 0.0)
    SetWindSpeed(state.wind + 0.0)
    SetArtificialLightsState(state.dark)
    SetArtificialLightsStateAffectsVehicles(false) -- headlights stay on
    local snow = state.kind == 'XMAS'
    ForceSnowPass(snow)
    SetForceVehicleTrails(snow)
    SetForcePedFootstepsTracks(snow)
end

AddStateBagChangeHandler(KEY, 'global', function(_, _, state) follow(state) end)
follow(GlobalState[KEY], true)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() or not GlobalState[KEY] then return end
    ClearWeatherTypePersist()
    SetArtificialLightsState(false)
    ForceSnowPass(false)
    SetForceVehicleTrails(false)
    SetForcePedFootstepsTracks(false)
end)

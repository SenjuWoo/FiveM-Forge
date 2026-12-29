RegisterNetEvent('{{name}}:work', function(token, work)
    if lib.progressActive() then return TriggerServerEvent('{{name}}:workDone', token, false) end

    local shown = {
        duration = work.ms,
        label = work.label,
        position = 'bottom',
        useWhileDead = false,
        canCancel = true,
        disable = { move = work.still, car = true, combat = true },
        prop = work.prop,
    }
    if work.anim then
        shown.anim = { dict = work.anim.dict, clip = work.anim.clip, flag = work.anim.flag or 49 }
    elseif work.scenario then
        shown.anim = { scenario = work.scenario }
    end
    TriggerServerEvent('{{name}}:workDone', token, lib.progressCircle(shown) == true)
end)

AddEventHandler('onResourceStop', function(resource)
    if resource == cache.resource and lib.progressActive() then lib.cancelProgress() end
end)

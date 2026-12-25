local own ---@type Look? the player's own clothes while a uniform is on
local uniform ---@type Look?
local removeActions = {} ---@type (fun())[]

local function takeOff()
    if own then Clothes.wear(cache.ped, own) end
    own, uniform = nil, nil
end

---@param look Look
local function putOn(look)
    own = own or Clothes.read(cache.ped)
    uniform = look
    if Clothes.wear(cache.ped, look) > 0 then
        lib.notify({ description = locale('missing_pack'), type = 'warning' })
    end
end

---@param locker integer index in Config.Lockers
local function openLocker(locker)
    local outfits, reason = lib.callback.await('{{name}}:list', false, locker)
    if not outfits then return lib.notify({ description = locale(reason or 'refused'), type = 'error' }) end

    local options = {}
    if own then
        options[1] = {
            title = locale('own_clothes'),
            icon = 'person-walking-arrow-right',
            onSelect = function()
                takeOff()
                TriggerServerEvent('{{name}}:off')
            end,
        }
    end
    for _, outfit in ipairs(outfits) do
        options[#options + 1] = {
            title = outfit.label,
            icon = 'shirt',
            onSelect = function()
                local look, refused = lib.callback.await('{{name}}:wear', false, locker, outfit.id)
                if look then return putOn(look) end
                lib.notify({ description = locale(refused or 'refused'), type = 'error' })
            end,
        }
    end
    lib.registerContext({ id = '{{ident}}_locker', title = locale('locker'), options = options })
    lib.showContext('{{ident}}_locker')
end

for i, locker in ipairs(Config.Lockers) do
    removeActions[i] = World.action({
        coords = locker.coords,
        radius = Config.Distance,
        label = locale('open_locker'),
        icon = 'shirt',
        onSelect = function() openLocker(i) end,
    })
end

-- The job changed, or the outfit needs a higher grade than the player has now.
RegisterNetEvent('{{name}}:undress', takeOff)

lib.callback.register('{{name}}:read', function() return Clothes.read(cache.ped) end)

---For scripts that load the saved skin again (respawn, clothing shop): puts the uniform back on. Returns false when none is worn.
exports('reapply', function()
    if not uniform then return false end
    Clothes.wear(cache.ped, uniform)
    return true
end)

-- illenium-appearance put the saved look on again: the uniform goes back on top.
AddEventHandler('illenium-appearance:client:appearanceApplied', function(_, source)
    if uniform and (source == 'load' or source == 'reloadSkin' or source == 'server') then Clothes.wear(cache.ped, uniform) end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    takeOff()
    for _, remove in ipairs(removeActions) do remove() end
end)

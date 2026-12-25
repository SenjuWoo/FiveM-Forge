local KEY = '+{{ident}}'
local current ---@type string? the counter the player stands at
local blips = {}

RegisterCommand(KEY, function()
    if current and not Page.open then TriggerServerEvent('{{name}}:open', current) end
end, false)
RegisterCommand('-{{ident}}', function() end, false)
RegisterKeyMapping(KEY, locale('key_name'), 'keyboard', Config.Key)

---@param shopId string
---@param balance { cash: integer, bank: integer }
RegisterNetEvent('{{name}}:open', function(shopId, balance)
    if shopId ~= current then return end -- walked away in the meantime

    Page.show({
        label = Config.Shops[shopId].label,
        categories = Config.Categories,
        goods = Config.Goods,
        maxPerItem = Config.MaxPerItem,
        balance = balance,
    })
end)

RegisterNUICallback('buy', function(data, cb)
    if current then TriggerServerEvent('{{name}}:buy', current, data.account, data.lines) end
    cb({ ok = current ~= nil })
end)

---@param result { ok: boolean, text: string, total: integer?, balance: table? }
RegisterNetEvent('{{name}}:result', function(result)
    if Page.open then Page.send('result', result) end
end)

CreateThread(function()
    AddTextEntry('{{ident}}_help', locale('help', ('~INPUT_%08X~'):format(joaat(KEY) & 0xFFFFFFFF)))

    for id, shop in pairs(Config.Shops) do
        local blip = AddBlipForCoord(shop.coords.x, shop.coords.y, shop.coords.z)
        SetBlipSprite(blip, Config.Blip.sprite)
        SetBlipColour(blip, Config.Blip.colour)
        SetBlipScale(blip, Config.Blip.scale)
        SetBlipAsShortRange(blip, true)
        BeginTextCommandSetBlipName('STRING')
        AddTextComponentSubstringPlayerName(shop.label)
        EndTextCommandSetBlipName(blip)
        blips[id] = blip
    end

    local r, g, b, a = table.unpack(Config.MarkerColour)
    while true do
        local position = GetEntityCoords(PlayerPedId())
        local inside, wait = nil, 500

        for id, shop in pairs(Config.Shops) do
            local distance = #(position - shop.coords)
            if distance < Config.MarkerDistance then
                wait = 0 -- markers and help texts last one frame
                DrawMarker(1, shop.coords.x, shop.coords.y, shop.coords.z - 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                    1.2, 1.2, 0.4, r, g, b, a, false, false, 2, false, nil, nil, false)
                if distance < Config.Distance then
                    inside = id
                    if not Page.open then DisplayHelpTextThisFrame('{{ident}}_help', false) end
                end
            end
        end

        current = inside
        if Page.open and not current then Page.hide() end -- pushed away, teleported or respawned
        Wait(wait)
    end
end)

AddEventHandler('onResourceStop', function(resource)
    if resource ~= GetCurrentResourceName() then return end
    for _, blip in pairs(blips) do RemoveBlip(blip) end
end)

for _, dealer in ipairs(Config.Dealer) do
    local key = '{{ident}}_dealer:' .. dealer.id
    local undo = {} ---@type fun()[]

    ---@param place integer?
    local function stand(place)
        for _, fn in ipairs(undo) do fn() end
        undo = {}
        local at = dealer.places[place or 1]
        undo[1] = World.npc({ model = dealer.model, coords = at, scenario = dealer.scenario })
        undo[2] = World.action({
            coords = at.xyz, radius = 2.0, label = locale('dealer_talk', dealer.name), icon = 'fa-solid fa-handshake',
            onSelect = function() TriggerServerEvent('{{name}}:dealer', dealer.id) end,
        })
        if dealer.blip then
            local blip = World.blip({ coords = at.xyz, sprite = dealer.blip.sprite, colour = dealer.blip.colour, scale = 0.8, label = dealer.name })
            undo[3] = function() World.removeBlip(blip) end
        end
    end
    AddStateBagChangeHandler(key, 'global', function(_, _, place) stand(place) end)
    stand(GlobalState[key])
end

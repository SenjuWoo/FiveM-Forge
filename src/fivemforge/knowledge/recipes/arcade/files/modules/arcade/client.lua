local match ---@type integer? the game of four in a row on the page

---Opens a view, after whatever is on the page now.
---@param view string
---@param data table
---@param closed fun()?
local function show(view, data, closed)
    if Page.open then
        Page.hide()
        Wait(50)
    end
    if not Page.show({ view = view, data = data }, closed) and closed then closed() end
end

RegisterNetEvent('{{name}}:arcade', function(id, game) show('arcade', { id = id, game = game }) end)

RegisterNUICallback('arcadeDone', function(data, cb)
    cb(lib.callback.await('{{name}}:arcadeDone', false, data.id, data.score) or false)
end)

RegisterNUICallback('arcadeAgain', function(_, cb)
    cb(lib.callback.await('{{name}}:arcadeAgain', false) or false)
end)

RegisterNetEvent('{{name}}:four', function(state)
    if match == state.id then
        Page.send('update', state)
    elseif not state.over then
        match = state.id
        show('four', state, function()
            TriggerServerEvent('{{name}}:fourLeave', state.id)
            if match == state.id then match = nil end
        end)
    end
end)

RegisterNUICallback('fourDrop', function(data, cb)
    cb({})
    if match then TriggerServerEvent('{{name}}:fourDrop', match, data.column) end
end)

for index, coords in ipairs(Config.Arcade.machines) do
    World.action({
        coords = coords, radius = 1.6, label = locale('arcade_use'), icon = 'fa-solid fa-gamepad',
        onSelect = function() TriggerServerEvent('{{name}}:arcadeMachine', index) end,
    })
end

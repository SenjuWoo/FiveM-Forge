-- The board is there while the key is held. It takes no focus: the player can go on driving and shooting.
local held = false

RegisterCommand('+{{ident}}', function()
    if held or Page.open or IsPauseMenuActive() then return end
    held = true
    Page.send('open', { title = Config.Title, columns = Config.Columns, tiles = Config.Tiles, rows = Config.Rows, me = GetPlayerServerId(PlayerId()) })
    CreateThread(function()
        while held do
            TriggerServerEvent('{{name}}:look')
            Wait(Config.Refresh * 1000)
        end
    end)
end, false)

RegisterCommand('-{{ident}}', function()
    if not held then return end
    held = false
    Page.send('close')
end, false)
RegisterKeyMapping('+{{ident}}', locale('key_name'), 'keyboard', Config.Key)

RegisterNetEvent('{{name}}:board', function(board)
    if held then Page.send('board', board) end
end)

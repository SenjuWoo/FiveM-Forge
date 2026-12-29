local playing ---@type integer? the game the page shows

---@param answer any nil when the player gave up
local function finish(answer)
    if not playing then return end
    TriggerServerEvent('{{name}}:gameDone', playing, answer)
    playing = nil
end

RegisterNetEvent('{{name}}:game', function(id, name, puzzle, seconds)
    if Page.open then -- the last game still shows its result, or a window of another module
        Page.hide()
        Wait(50)
    end
    playing = id
    if not Page.show({ view = 'minigame', data = { game = name, puzzle = puzzle, seconds = seconds } }, finish) then finish() end
end)

RegisterNetEvent('{{name}}:gameOver', function()
    playing = nil
    Page.hide()
end)

RegisterNUICallback('gameGuess', function(guess, cb)
    cb(playing and lib.callback.await('{{name}}:gameGuess', false, playing, guess) or false)
end)

RegisterNUICallback('gameDone', function(answer, cb)
    cb({})
    finish(answer.answer)
end)

local function enter()
    local answer
    repeat
        answer = lib.callback.await('{{name}}:enter')
        if not answer then Wait(5000) end -- the database is slow or away
    until answer

    if answer.character then -- the resource restarted while the player was in the game
        Character.begin(answer.character)
    else
        Selection.open(answer.characters)
    end
end

CreateThread(function()
    while not NetworkIsSessionStarted() do Wait(100) end

    if GetResourceState('spawnmanager') == 'started' then -- it would spawn the player on its own
        exports.spawnmanager:setAutoSpawn(false)
    end
    enter()
end)

RegisterNetEvent('{{name}}:client:unloaded', enter)

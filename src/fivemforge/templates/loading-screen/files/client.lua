-- Takes the screen away when the player stands in the city. A character selection does that itself; then this finds nothing to do.
local LIMIT = 60 -- seconds in the session after which the screen goes away in any case

local done = false

local function finish()
    if done then return end
    done = true

    SendLoadingScreenMessage(json.encode({ eventName = 'leave' }))
    Wait(600) -- the page fades to black
    ShutdownLoadingScreen()
    ShutdownLoadingScreenNui()
end

AddEventHandler('playerSpawned', finish) -- spawnmanager

RegisterNetEvent('esx:playerLoaded', finish)
RegisterNetEvent('QBCore:Client:OnPlayerLoaded', finish)
AddEventHandler('ox:playerLoaded', finish)

CreateThread(function()
    while not NetworkIsSessionStarted() do Wait(500) end
    Wait(LIMIT * 1000)
    finish()
end)

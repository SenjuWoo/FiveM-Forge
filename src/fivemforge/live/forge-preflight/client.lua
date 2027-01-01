-- Test servers only. Puts the player at the place of the test, at noon and in clear weather, and asks one short question after the other.
-- Each answer is a line in the log of the client: PREFLIGHT|shop|1a2b3c4d|yes. /preflight asks everything again.
local YES <const>, NO <const> = 246, 249 -- the keys Y and N

local text ---@type string?
local busy = false

---@param at number[] x, y, z and maybe a heading
local function go(at)
    local ped = PlayerPedId()
    FreezeEntityPosition(ped, true)
    SetEntityCoordsNoOffset(ped, at[1], at[2], at[3] + 1.0, false, false, false)
    if at[4] then SetEntityHeading(ped, at[4]) end
    local from = GetGameTimer()
    while not HasCollisionLoadedAroundEntity(ped) and GetGameTimer() - from < 15000 do
        RequestCollisionAtCoord(at[1], at[2], at[3])
        Wait(50)
    end
    FreezeEntityPosition(ped, false)
end

---@return boolean yes
local function answer()
    while true do
        Wait(0)
        if IsControlJustPressed(0, YES) then return true end
        if IsControlJustPressed(0, NO) then return false end
    end
end

local function ask()
    if busy then return end
    busy = true
    local list = Preflight.ask or {}
    for i, q in ipairs(list) do
        text = ('%d of %d, %s: %s~n~Try it, then  ~g~Y~s~ yes   ~r~N~s~ no'):format(i, #list, q.resource, q.text)
        local yes = answer()
        print(('PREFLIGHT|%s|%s|%s'):format(q.resource, q.id, yes and 'yes' or 'no'))
        Wait(300)
    end
    text = #list > 0 and 'Thank you. On the PC: fivemforge preflight read' or nil
    busy = false
    SetTimeout(15000, function()
        if not busy then text = nil end
    end)
end

CreateThread(function()
    while true do
        if text then
            SetTextFont(4)
            SetTextScale(0.0, 0.45)
            SetTextCentre(true)
            SetTextOutline()
            BeginTextCommandDisplayText('CELL_EMAIL_BCON') -- a text of several pieces with 99 characters each
            for i = 1, #text, 99 do AddTextComponentSubstringPlayerName(text:sub(i, i + 98)) end
            EndTextCommandDisplayText(0.5, 0.06)
            Wait(0)
        else
            Wait(500)
        end
    end
end)

RegisterNetEvent('forge-preflight:go', function()
    if source ~= 65535 then return end -- 65535 is the server
    print(('PREFLIGHT|-|run|%s %s %d'):format(Preflight.run, GetConvar('gamename', 'gta5'), GetGameBuildNumber()))
    if Preflight.at then go(Preflight.at) end
    NetworkOverrideClockTime(12, 0, 0)
    SetWeatherTypeNowPersist('EXTRASUNNY')
    RegisterCommand('preflight', ask, false)
    ask()
end)

CreateThread(function()
    while not NetworkIsSessionStarted() or not DoesEntityExist(PlayerPedId()) do Wait(250) end
    Wait(3000) -- whoever spawns the player is done by then
    TriggerServerEvent('forge-preflight:ready')
end)

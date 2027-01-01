-- Test servers only. Puts the player at the place of the test, at noon and in clear weather, and asks one short question after the other.
-- Each answer is a line in the log of the client and of the server: PREFLIGHT|shop|1a2b3c4d|yes. After a no the player may type what is
-- wrong. /preflight asks everything again, /preflight <words> sends a remark with the place where the player stands.
local YES <const>, NO <const> = 246, 249 -- the keys Y and N

local text ---@type string?
local busy = false
local held ---@type string? the probe that uses the keys now

---@param resource string
---@param id string the id of a question, or said
---@param word string
local function tell(resource, id, word)
    word = word:gsub('%^%d', ''):gsub('[|%c]', ' ')
    print(('PREFLIGHT|%s|%s|%s'):format(resource, id, word))
    TriggerServerEvent('forge-preflight:said', resource, id, word)
end

---@param resource string
---@param words string?
local function remark(resource, words)
    if not words or not words:find('%S') then return end
    local at = GetEntityCoords(PlayerPedId())
    tell(resource, 'said', ('%.1f,%.1f,%.1f %s'):format(at.x, at.y, at.z, words))
end

---@param title string
---@return string? words nil when the player leaves it with Escape
local function typed(title)
    AddTextEntry('FORGE_PREFLIGHT', title)
    DisplayOnscreenKeyboard(1, 'FORGE_PREFLIGHT', '', '', '', '', '', 200)
    while UpdateOnscreenKeyboard() == 0 do Wait(0) end
    return UpdateOnscreenKeyboard() == 1 and GetOnscreenKeyboardResult() or nil
end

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
        while held do Wait(300) end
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
        if not yes then remark(q.resource, typed('What is wrong? Enter sends it, Escape leaves it out')) end
        tell(q.resource, q.id, yes and 'yes' or 'no')
        Wait(300)
    end
    while #list > 0 do
        text = 'Is there anything else to change?~n~~g~Y~s~ yes, I write it   ~r~N~s~ no, that is all'
        if not answer() then break end
        remark('-', typed('What shall change? Enter sends it'))
        Wait(300)
    end
    if #list > 0 then
        tell('-', 'done', 'yes')
        text = 'Thank you. Later:  /preflight  and your words'
    end
    busy = false
    SetTimeout(15000, function()
        if not busy then text = nil end
    end)
end

CreateThread(function()
    while true do
        if text and not held then
            SetTextFont(4)
            SetTextScale(0.0, 0.45)
            SetTextCentre(true)
            SetTextOutline()
            BeginTextCommandDisplayText('CELL_EMAIL_BCON') -- a text of several pieces with 99 characters each
            for i = 1, #text, 99 do AddTextComponentSubstringPlayerName(text:sub(i, i + 98)) end
            EndTextCommandDisplayText(0.5, 0.16) -- below the text of the probe
            Wait(0)
        else
            Wait(500)
        end
    end
end)

AddEventHandler('forge-preflight:hold', function(probe)
    held = probe
end)

TriggerEvent('forge-preflight:here') -- a probe that runs already says so

AddEventHandler('onClientResourceStop', function(name)
    if name == held then held = nil end
end)

RegisterNetEvent('forge-preflight:go', function()
    if source ~= 65535 then return end -- 65535 is the server
    tell('-', 'run', ('%s %s %d'):format(Preflight.run, GetConvar('gamename', 'gta5'), GetGameBuildNumber()))
    if Preflight.at then go(Preflight.at) end
    NetworkOverrideClockTime(12, 0, 0)
    SetWeatherTypeNowPersist('EXTRASUNNY')
    RegisterCommand('preflight', function(_, _, raw)
        local words = raw:match('^%S+%s+(.+)$')
        if words then return remark('-', words) end
        ask()
    end, false)
    ask()
end)

CreateThread(function()
    while not NetworkIsSessionStarted() or not DoesEntityExist(PlayerPedId()) do Wait(250) end
    Wait(3000) -- whoever spawns the player is done by then
    TriggerServerEvent('forge-preflight:ready')
end)

-- Test servers and localGame only. Runs ForgeProbe over ForgeProbeList by itself, then shows every asset and asks the player.
-- /probe does everything again, /probe look only the questions.
local YES <const>, NO <const>, STOP <const> = 246, 249, 178 -- the keys Y, N and Delete

local steps, failed = 0, 0
local text ---@type string?
local busy = false
local crashed = {} ---@type table<string, string> what the server saw the game go away on
local online = GetCurrentServerEndpoint() ~= nil -- nil in localGame

---@param message string?
local function tell(message)
    text = message
end

-- To the server at once: when the game crashes later, these are safe.
local function add(rows)
    for _, row in ipairs(rows) do
        steps = steps + 1
        if not row.ok then failed = failed + 1 end
    end
    if online then TriggerServerEvent('forge-probe:steps', rows) end
end

---@param phase 'started'|'measured'|'finished'
local function report(phase)
    local about = ForgeProbeAbout and (' %s/%s/%s'):format(ForgeProbeAbout.what, ForgeProbeAbout.forge, ForgeProbeAbout.edition) or ''
    local value = phase == 'started' and ('%s %s %d%s'):format(GetCurrentResourceName(), GetConvar('gamename', 'gta5'), GetGameBuildNumber(), about)
        or ('%d steps, %d failed'):format(steps, failed)
    print(('PROBE|-|-|%s|%s|%s'):format(phase, failed == 0 and 'ok' or 'FAIL', value))
    if online then TriggerServerEvent('forge-probe:phase', phase, GetConvar('gamename', 'gta5'), GetGameBuildNumber()) end
end

local function measure()
    for i, entry in ipairs(ForgeProbeList) do
        tell(('Probe %d of %d: %s %s'):format(i, #ForgeProbeList, entry.kind, entry.name))
        if online then TriggerServerEvent('forge-probe:begin', i) end -- after a crash the server still knows which one it was
        local reason = crashed[entry.kind .. ' ' .. entry.name]
        add(reason and { { kind = entry.kind, name = entry.name, step = 'the game went away', ok = false, value = reason } } or ForgeProbe.run(entry))
    end
    report('measured')
end

-- One picture of every asset, for the report. Without a server nobody could keep them.
local function photograph()
    if not online or not ForgeProbe.picture then return end
    local taken = 0
    for i, entry in ipairs(ForgeProbeList) do
        if entry.look and entry.kind ~= 'sound' and not crashed[entry.kind .. ' ' .. entry.name] and ForgeProbe.show(entry, true) then
            tell(nil)
            Wait(1500) -- textures of the first moment are the small ones
            local picture = ForgeProbe.picture()
            if picture then
                taken = taken + 1
                TriggerLatentServerEvent('forge-probe:picture', 1500000, i, picture)
            end
            tell(('Pictures: %d'):format(taken))
        end
    end
    ForgeProbe.clean()
    report('pictured')
end

---@return boolean? yes nil ends the questions
local function answer()
    while true do
        Wait(0)
        if IsControlJustPressed(0, YES) then return true end
        if IsControlJustPressed(0, NO) then return false end
        if IsControlJustPressed(0, STOP) then return nil end
    end
end

-- Every asset in front of the player, with one question each.
local function look()
    for i, entry in ipairs(ForgeProbeList) do
        if entry.look and not crashed[entry.kind .. ' ' .. entry.name] and ForgeProbe.show(entry) then
            tell(('%d of %d: %s %s~n~%s~n~~g~Y~s~ yes   ~r~N~s~ no   Delete ends'):format(i, #ForgeProbeList, entry.kind, entry.name, entry.look))
            local yes = answer()
            if yes == nil then return end
            print(('PROBE|%s|%s|person: %s|%s|'):format(entry.kind, entry.name, entry.look, yes and 'ok' or 'FAIL'))
            add({ { kind = entry.kind, name = entry.name, step = 'person: ' .. entry.look, ok = yes } })
        end
    end
end

---@param questions_only boolean
local function run(questions_only)
    if busy then return end
    busy, steps, failed = true, 0, 0
    TriggerEvent('forge-preflight:hold', GetCurrentResourceName()) -- its questions use the same keys
    local fine, why = pcall(function()
        report('started')
        if not questions_only then
            measure()
            photograph()
        end
        look()
        report('finished')
        ForgeProbe.leave()
    end)
    TriggerEvent('forge-preflight:hold')
    if not fine then
        busy = false
        tell(nil)
        error(why, 0)
    end
    tell(('Finished: %d steps, %d failed.~n~On the PC: fivemforge probe read'):format(steps, failed))
    busy = false
    SetTimeout(15000, function()
        if not busy then text = nil end
    end)
end

AddEventHandler('forge-preflight:here', function()
    if busy then TriggerEvent('forge-preflight:hold', GetCurrentResourceName()) end
end)

CreateThread(function()
    while true do
        if text then
            SetTextFont(4)
            SetTextScale(0.0, 0.5)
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

local function start()
    RegisterCommand('probe', function(_, args) run(args[1] == 'look') end, false)
    run(false)
end

RegisterNetEvent('forge-probe:go', function(gone)
    if source ~= 65535 then return end -- 65535 is the server
    crashed = gone
    start()
end)

CreateThread(function()
    local from = GetGameTimer()
    while not DoesEntityExist(PlayerPedId()) or (not NetworkIsSessionStarted() and GetGameTimer() - from < 15000) do Wait(250) end
    Wait(3000) -- whoever spawns the player is done by then
    ShutdownLoadingScreen()
    ShutdownLoadingScreenNui()
    DoScreenFadeIn(0)
    if online then TriggerServerEvent('forge-probe:ready') else start() end
end)

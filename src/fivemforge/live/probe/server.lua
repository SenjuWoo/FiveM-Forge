-- Test servers only: lets the first player run the probe and writes result.json into this resource, also when the client crashes.
local NAME <const> = GetCurrentResourceName()
local MAX_SLOTS <const>, MAX_STEPS <const> = 10, 20000
local PHASES <const> = { started = true, measured = true, finished = true }

local slots = GetConvarInt('sv_maxClients', 30)
if slots > MAX_SLOTS then
    print(('^1The probe in %s does nothing: sv_maxClients is %d, it only works up to %d.^7'):format(NAME, slots, MAX_SLOTS))
    return
end

local tester ---@type integer?
local running ---@type { kind: string, name: string }?
local crashed = {} ---@type table<string, string> the asset that was loading when the game went away, and why
local result = { steps = {} }

---@param finished boolean
local function save(finished)
    result.finished, result.resource, result.at = finished, NAME, os.date('!%Y-%m-%dT%H:%M:%SZ')
    SaveResourceFile(NAME, 'result.json', json.encode(result, { indent = true }), -1)
end

RegisterNetEvent('forge-probe:ready', function()
    if tester then return end
    tester = source
    TriggerClientEvent('forge-probe:go', tester, crashed) -- they are left out this time
end)

RegisterNetEvent('forge-probe:begin', function(index)
    local entry = source == tester and ForgeProbeList[index]
    if entry then running = { kind = entry.kind, name = entry.name } end
end)

RegisterNetEvent('forge-probe:steps', function(rows)
    if source ~= tester or type(rows) ~= 'table' or #rows + #result.steps > MAX_STEPS then return end
    running = nil
    for _, row in ipairs(rows) do result.steps[#result.steps + 1] = row end
end)

RegisterNetEvent('forge-probe:phase', function(phase, game, build)
    if source ~= tester or not PHASES[phase] or type(game) ~= 'string' or type(build) ~= 'number' then return end
    if phase == 'started' then
        result = { game = game:sub(1, 40), build = build, steps = {} }
        return
    end
    result.measured = true
    save(phase == 'finished')
    local failed = 0
    for _, step in ipairs(result.steps) do if not step.ok then failed = failed + 1 end end
    print(('PROBE: %s, %d steps, %d failed, see %s/result.json'):format(phase, #result.steps, failed, NAME))
end)

AddEventHandler('playerDropped', function(reason)
    if source ~= tester then return end
    tester = nil
    if not running then return end
    result.during, result.reason = running, reason
    crashed[running.kind .. ' ' .. running.name] = reason
    save(false)
    print(('^1PROBE: the client left during %s %s: %s^7'):format(running.kind, running.name, reason))
    running = nil
end)

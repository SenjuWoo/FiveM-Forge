-- /forge in the chat: look at what stands there, copy it, place something, without a word on the command line of the PC.
if GetConvar('forge_live', '') ~= '1' then return end -- the server half refuses to work here

local look = Live.look
local open, seen, note, noteEnd = false, nil, '', 0
local KEY = { point = 157, me = 158, model = 160, all = 164, again = 165, hide = 178 }

local HELP = {
    '/forge            look at things: 1 to 4 copy, 5 places the same again, Delete hides a prop of the map',
    '/forge <model>    place a prop, a ped or a vehicle where you aim',
    '/forge zone [name], sphere [name], spot [name]    a box, a ball or a point with a direction',
    '/forge list, edit <number>, remove [number], undo, clear    what is placed',
    '/forge resume    bring back what was placed before the last restart',
}

local function tell(text)
    TriggerEvent('chat:addMessage', { args = { '^5forge', text } })
end

local function flash(text)
    note, noteEnd = text, GetGameTimer() + 1800
end

local function place(args)
    local ok, r = pcall(Live.place, args, look)
    if not ok then return tell('^1' .. tostring(r)) end
    if args.mode == 'list' then
        if #r.items == 0 then tell('nothing is placed yet') end
        for i, d in ipairs(r.items) do tell(('%d  %s'):format(i, Live.lua(d))) end
        if #r.items > 0 then tell('write it into a file: fivemforge live place apply --to <file.lua> --name <block>') end
    elseif r.preview then
        open = false
    end
    return r
end

local WORDS = { list = true, remove = true, edit = true, undo = true, redo = true, clear = true, cancel = true, confirm = true, snap = true, hide = true }
local SIZES = { zone = { 2, 2, 2 }, sphere = { 1.5 } }

local function run(words)
    local word = (words[1] or ''):lower()
    if word == '' then
        open = not open
    elseif word == 'help' then
        for _, line in ipairs(HELP) do tell(line) end
    elseif word == 'resume' then
        TriggerServerEvent('forge-live:resume')
    elseif WORDS[word] then
        place({ mode = word, index = tonumber(words[2]) })
    elseif word == 'zone' or word == 'sphere' or word == 'spot' then
        place({ mode = 'start', kind = word, name = words[2], size = SIZES[word], rot = { 0, 0, GetEntityHeading(PlayerPedId()) } })
    elseif #words > 1 then
        tell('one model name, or: /forge help')
    else
        place({ mode = 'start', model = word })
    end
end

RegisterCommand('forge', function(_, words)
    CreateThread(function() run(words) end)
end, false)
TriggerEvent('chat:addSuggestion', '/forge', 'Look at things, copy coordinates, place props, peds, vehicles and zones', {
    { name = 'model | zone | sphere | spot | list | edit | remove | undo | clear | resume | help', help = 'nothing: look at what you aim at' },
})

RegisterNetEvent('forge-live:placed', function(items, before)
    if source ~= 65535 then return end
    if type(items) ~= 'table' or #items == 0 then return tell('nothing was placed before') end
    CreateThread(function()
        local r = place({ mode = 'load', items = items, last = true, again = not before })
        if r then tell(('%d things are back%s'):format(#r.items, before and ', of the list before the present one' or '')) end
    end)
end)

-- ---- looking ---------------------------------------------------------------------------------------------------------------------

local function text(v, heading)
    if heading then return ('vector4(%.4f, %.4f, %.4f, %.2f)'):format(v.x, v.y, v.z, heading) end
    return ('vector3(%.4f, %.4f, %.4f)'):format(v.x, v.y, v.z)
end

local function draw()
    local e = seen.entity
    DrawRect(0.235, 0.153, 0.39, 0.206, 9, 15, 24, 220)
    Live.line(0.063, e and ('%s   %s'):format(e.kind:upper(), e.name or ('0x%08X'):format(e.model)) or 'NOTHING BUT THE GROUND', 103, 228, 216)
    Live.line(0.094, ('Point   %s%s'):format(text(seen.pos), seen.distance and ('     %.1f m'):format(seen.distance) or ''))
    local from = e and (e.script and 'of ' .. e.script or e.net and 'networked, ' .. e.net or 'of the map or local')
    Live.line(0.122, e and ('Thing  %s    %s'):format(text(e.pos, e.heading), from) or ('%s, %s'):format(seen.street or '', seen.zone or ''))
    Live.line(0.155, '1  Copy the point      2  Copy where I stand      3  Copy the name', 204, 217, 235)
    Live.line(0.183, '4  Copy all      5  Place the same      Del  Hide it', 204, 217, 235)
    Live.line(0.215, GetGameTimer() < noteEnd and note or '/forge again closes this', 255, 210, 130)
    if e and e.handle and DoesEntityExist(e.handle) then
        local low, high = GetModelDimensions(e.model)
        local p, r = GetEntityCoords(e.handle), GetEntityRotation(e.handle, 2)
        Live.box({ p.x, p.y, p.z }, { r.x, r.y, r.z }, { low.x, low.y, low.z }, { high.x, high.y, high.z }, 103, 228, 216)
    end
end

local function copy(value, what)
    Live.copy(value)
    flash(what .. ' copied')
end

local actions = {}

function actions.point() copy(text(seen.pos), 'point') end

function actions.me()
    local ped = PlayerPedId()
    copy(text(GetEntityCoords(ped), GetEntityHeading(ped)), 'your place')
end

function actions.model()
    if seen.entity then copy(seen.entity.name or tostring(seen.entity.model), 'name') end
end

function actions.all()
    local e, out = seen.entity, { pos = seen.pos, street = seen.street, zone = seen.zone, interior = seen.interior }
    if e then out.entity = { kind = e.kind, name = e.name, model = e.model, pos = e.pos, heading = e.heading, net = e.net, script = e.script } end
    copy(json.encode(out), 'all')
end

function actions.again()
    local e = seen.entity
    if not (e and e.name) then return flash('aim at a thing whose name is known') end
    place({ mode = 'start', model = e.name, at = { e.pos.x, e.pos.y, e.pos.z }, rot = { 0, 0, e.heading } })
end

function actions.hide()
    local r = place({ mode = 'hide' })
    if r then flash('hidden; /forge remove brings it back') end
end

CreateThread(function()
    local last = 0
    while true do
        if open and not IsPauseMenuActive() and not IsNuiFocused() then
            local now = GetGameTimer()
            if not seen or now - last > 100 then seen, last = look(true), now end
            draw()
            for name, key in pairs(KEY) do
                DisableControlAction(0, key, true)
                if IsDisabledControlJustPressed(0, key) then
                    actions[name]()
                    if not open then break end
                end
            end
        end
        Wait(open and 0 or 250)
    end
end)

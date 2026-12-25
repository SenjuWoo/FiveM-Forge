--@if menu=nui
-- The menu page: a list with search. It gets everything once, when it asks for it.
local open = false

---@param on boolean
local function show(on)
    if open == on then return end
    open = on
    SetNuiFocus(on, on)
    SendNUIMessage({ action = on and 'open' or 'close', data = { walk = Emotes.walking() or '' } })
end

RegisterNUICallback('ready', function(_, cb)
    local emotes, walks = {}, {}
    for i, emote in ipairs(Config.Emotes) do emotes[i] = { id = emote.id, label = emote.label, group = emote.group } end
    for i, walk in ipairs(Config.Walks) do walks[i] = { id = walk.id, label = walk.label } end
    cb({
        emotes = emotes,
        walks = walks,
        command = '/' .. Config.Command,
        texts = { title = locale('title'), search = locale('search'), nothing = locale('nothing'), walks = locale('walks'), normal = locale('normal') },
    })
end)

RegisterNUICallback('play', function(data, cb)
    show(false)
    cb({})
    Emotes.play(data.id)
end)

RegisterNUICallback('walk', function(data, cb)
    show(false)
    cb({})
    Emotes.walk(data.id)
end)

RegisterNUICallback('close', function(_, cb)
    show(false)
    cb({})
end)

RegisterCommand('emotes', function() show(not open) end, false)
--@else
-- The menu, made of ox_lib context menus: groups first, then the emotes of a group.
local groups, order = {}, {}
for _, emote in ipairs(Config.Emotes) do
    if not groups[emote.group] then
        groups[emote.group] = {}
        order[#order + 1] = emote.group
    end
    local options = groups[emote.group]
    options[#options + 1] = { title = emote.label, description = ('/%s %s'):format(Config.Command, emote.id), onSelect = function() Emotes.play(emote.id) end }
end

local main = {}
for index, group in ipairs(order) do
    local id = '{{ident}}_' .. index
    lib.registerContext({ id = id, title = group, menu = '{{ident}}', options = groups[group] })
    main[index] = { title = group, menu = id, arrow = true }
end

local walks = { { title = locale('normal'), onSelect = function() Emotes.walk() end } }
for _, walk in ipairs(Config.Walks) do
    walks[#walks + 1] = { title = walk.label, onSelect = function() Emotes.walk(walk.id) end }
end
lib.registerContext({ id = '{{ident}}_walks', title = locale('walks'), menu = '{{ident}}', options = walks })
main[#main + 1] = { title = locale('walks'), menu = '{{ident}}_walks', arrow = true }
lib.registerContext({ id = '{{ident}}', title = locale('title'), options = main })

RegisterCommand('emotes', function() lib.showContext('{{ident}}') end, false)
--@end
RegisterKeyMapping('emotes', locale('key_menu'), 'keyboard', Config.MenuKey)

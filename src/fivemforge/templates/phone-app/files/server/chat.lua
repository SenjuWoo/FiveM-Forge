-- Rooms with nicknames. Who wrote a message is kept, but never sent to a player: a moderator finds it in the server console.
local names = App.load('names') ---@type table<string, string>
local rooms = {} ---@type table<string, { id: integer, by: string, name: string, text: string, at: integer }[]>
for _, room in ipairs(Config.Rooms) do rooms[room.id] = App.load('room:' .. room.id) end

---@param message table
---@param me string
---@return table
local function shown(message, me) return { id = message.id, name = message.name, text = message.text, at = message.at, mine = message.by == me or nil } end

---@param src integer
---@return string
local function nickname(src) return names[App.id(src)] or App.name(src) end

---The rooms with their newest message.
function App.actions.start(src)
    local me, list = App.id(src), {}
    for id, messages in pairs(rooms) do
        list[id] = { last = messages[#messages] and shown(messages[#messages], me), newest = messages[#messages] and messages[#messages].id or 0 }
    end
    return { name = nickname(src), rooms = list, moderator = IsPlayerAceAllowed(tostring(src), '{{name}}.moderate') }
end

function App.actions.read(src, data)
    local messages, me, list = rooms[data.room], App.id(src), {}
    if not messages then return { problem = 'no_answer' } end
    for i, message in ipairs(messages) do list[i] = shown(message, me) end
    return { messages = list }
end

function App.actions.write(src, data)
    local messages, text = rooms[data.room], App.text(data.text, Config.Letters)
    if not messages or not text then return { problem = 'not_sent' } end
    if not Guard.allow(src, 'write', 0.5, 4) then return { problem = 'slow_down' } end

    local message = { id = (messages[#messages] and messages[#messages].id or 0) + 1, by = App.id(src), name = nickname(src), text = text, at = os.time() }
    messages[#messages + 1] = message
    if #messages > Config.Kept then table.remove(messages, 1) end
    App.save('room:' .. data.room, messages)
    print(('[{{name}}] %s, %s (%s): %s'):format(data.room, message.name, GetPlayerName(src), text))
    App.push(-1, 'message', { room = data.room, message = shown(message, '') })
    return { id = message.id }
end

---Takes a message back: the own one, or any one for a moderator (add_ace group.admin {{name}}.moderate allow).
function App.actions.delete(src, data)
    local messages, id = rooms[data.room], Guard.int(data.id, 1, 1 << 40)
    for i, message in ipairs(messages or {}) do
        if message.id == id and (message.by == App.id(src) or IsPlayerAceAllowed(tostring(src), '{{name}}.moderate')) then
            table.remove(messages, i)
            App.save('room:' .. data.room, messages)
            App.push(-1, 'gone', { room = data.room, id = id })
            return { ok = true }
        end
    end
    return { problem = 'not_now' }
end

function App.actions.rename(src, data)
    local name, me = App.text(data.name, 20), App.id(src)
    if not name then return { problem = 'bad_name' } end
    for id, other in pairs(names) do
        if id ~= me and other:lower() == name:lower() then return { problem = 'name_taken' } end
    end
    names[me] = name
    App.save('names', names)
    return { name = name }
end

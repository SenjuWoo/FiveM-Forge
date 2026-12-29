-- Profiles, likes and matches. A player learns that somebody liked them only when both did.
local store = App.load('people') -- { next, people = { [id] = profile }, likes = { [id] = { [number] = true, false or 'never' } }, matches = { ... } }
store.next, store.people, store.likes, store.matches = store.next or 1, store.people or {}, store.likes or {}, store.matches or {}

local LOOKS <const> = { skin = 6, hair = 7, colour = 6, coat = 6, backdrop = 6, extra = 4 } -- how many of each web/portrait.js can draw
local interests = {} ---@type table<string, true>
for _, one in ipairs(Config.Interests) do interests[one.id] = true end

local function keep() App.save('people', store) end

---@param id string
---@return table
local function shown(id)
    local one = store.people[id]
    return { number = one.number, name = one.name, age = one.age, about = one.about, interests = one.interests, look = one.look }
end

---@param number any what a page sent
---@return string? id
local function byNumber(number)
    for id, one in pairs(store.people) do
        if one.number == number then return id end
    end
end

---@param me string
---@param other string
---@return table?
local function matchOf(me, other)
    for _, match in ipairs(store.matches) do
        if match.a == me and match.b == other or match.a == other and match.b == me then return match end
    end
end

---@param me string
---@return table[]
local function matches(me)
    local list = {}
    for _, match in ipairs(store.matches) do
        local other = match.a == me and match.b or match.b == me and match.a
        if other and store.people[other] then
            local last = match.messages[#match.messages]
            list[#list + 1] = { who = shown(other), last = last and { text = last.text, mine = last.by == me or nil, at = last.at }, at = last and last.at or match.at }
        end
    end
    table.sort(list, function(a, b) return a.at > b.at end)
    return list
end

---Everybody this player has not decided about, in a new order every time.
---@param me string
---@return table[]
local function deck(me)
    local list, mine = {}, store.likes[me] or {}
    for id, one in pairs(store.people) do
        if id ~= me and not one.hidden and mine[tostring(one.number)] == nil then list[#list + 1] = shown(id) end
    end
    for i = #list, 2, -1 do
        local j = math.random(i)
        list[i], list[j] = list[j], list[i]
    end
    while #list > 25 do list[#list] = nil end
    return list
end

function App.actions.start(src)
    local me = App.id(src) ---@cast me string
    if not store.people[me] then return { name = App.name(src) } end
    return { me = shown(me), hidden = store.people[me].hidden, deck = deck(me), matches = matches(me) }
end

function App.actions.profile(src, data)
    local name, about = App.text(data.name, 24), data.about == '' and '' or App.text(data.about, Config.Letters.about)
    local age = Guard.int(data.age, Config.Age.least, Config.Age.most)
    if not name or not about or not age then return { problem = not age and 'bad_age' or 'bad_profile' } end

    local look, chosen, seen = {}, {}, {}
    for part, many in pairs(LOOKS) do look[part] = type(data.look) == 'table' and Guard.int(data.look[part], 0, many - 1) or 0 end
    for _, id in ipairs(type(data.interests) == 'table' and data.interests or {}) do
        if type(id) == 'string' and interests[id] and not seen[id] and #chosen < 4 then
            seen[id] = true
            chosen[#chosen + 1] = id
        end
    end

    local me = App.id(src) ---@cast me string
    local old = store.people[me]
    store.people[me] = { number = old and old.number or store.next, name = name, age = age, about = about, interests = chosen, look = look, hidden = data.hidden == true or nil }
    if not old then store.next = store.next + 1 end
    keep()
    return App.actions.start(src)
end

function App.actions.choose(src, data)
    local me, other = App.id(src), byNumber(data.number)
    if not store.people[me] or not other or other == me or type(data.like) ~= 'boolean' then return { problem = 'not_now' } end

    store.likes[me] = store.likes[me] or {}
    if store.likes[me][tostring(data.number)] ~= nil then return { problem = 'not_now' } end
    store.likes[me][tostring(data.number)] = data.like
    local back = store.likes[other] and store.likes[other][tostring(store.people[me].number)] == true
    local match = data.like and back and not matchOf(me, other)
    if match then
        store.matches[#store.matches + 1] = { a = me, b = other, at = os.time(), messages = {} }
        local there = App.online(other)
        if there then App.push(there, 'match', { who = shown(me) }, locale('match_note', store.people[me].name)) end
    end
    keep()
    return { match = match or nil }
end

---The ones passed over come back.
function App.actions.again(src)
    local me = App.id(src) ---@cast me string
    for number, like in pairs(store.likes[me] or {}) do
        if like == false then store.likes[me][number] = nil end
    end
    keep()
    return App.actions.start(src)
end

function App.actions.read(src, data)
    local me, other = App.id(src), byNumber(data.number)
    local match = other and matchOf(me, other)
    if not match then return { problem = 'not_now' } end
    local list = {}
    for i, message in ipairs(match.messages) do list[i] = { text = message.text, at = message.at, mine = message.by == me or nil } end
    return { messages = list }
end

function App.actions.write(src, data)
    local me, other, text = App.id(src), byNumber(data.number), App.text(data.text, Config.Letters.message)
    local match = other and matchOf(me, other)
    if not match or not text then return { problem = 'not_sent' } end
    if not Guard.allow(src, 'write', 1, 5) then return { problem = 'slow_down' } end

    match.messages[#match.messages + 1] = { by = me, text = text, at = os.time() }
    if #match.messages > Config.Kept then table.remove(match.messages, 1) end
    keep()
    local there = App.online(other)
    if there then App.push(there, 'message', { number = store.people[me].number, message = { text = text, at = os.time() } }, locale('message_note', store.people[me].name)) end
    return { ok = true }
end

---Ends a match for both, with all its messages. They do not see each other again.
function App.actions.part(src, data)
    local me, other = App.id(src), byNumber(data.number)
    for i, match in ipairs(store.matches) do
        if other and (match.a == me and match.b == other or match.a == other and match.b == me) then
            table.remove(store.matches, i)
            store.likes[me][tostring(data.number)], store.likes[other][tostring(store.people[me].number)] = 'never', 'never'
            keep()
            local there = App.online(other)
            if there then App.push(there, 'parted', { number = store.people[me].number }) end
            return App.actions.start(src)
        end
    end
    return { problem = 'not_now' }
end

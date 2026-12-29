-- Conversations: the server shows a part, checks the answer, takes the price, gives the reward and goes on.
People = {}

local REACH <const> = 4.0

local words = {} ---@type table<string, fun(src: integer, value: any, person: table): string?>
local persons = {} ---@type table<string, table>
for _, person in ipairs(Config.People) do persons[person.id] = person end

---A word of your own in an answer: { text = 'Let me see.', fireworks = 3 } calls fn(src, 3, person). It may return a text for the player.
---@param word string
---@param fn fun(src: integer, value: any, person: table): string?
function People.on(word, fn) words[word] = fn end

---@param src integer
---@param person table
---@param part string
---@param index integer
---@return string
local function key(src, person, part, index) return ('people:%s:%s:%s:%d'):format(person.id, part, Framework.charId(src), index) end

---@param src integer
---@param person table
---@param part string
---@return table?
local function window(src, person, part)
    local node = (Config.Talk[person.id] or {})[part]
    if not node then return nil end
    local rows = {}
    for i, answer in ipairs(node.answers) do
        local ok, why = Can.check(src, answer.needs)
        local left = answer.every and Cooldown.left(key(src, person, part, i)) or 0
        if left > 0 then ok, why = false, locale('people_wait', Cooldown.text(left)) end
        rows[i] = { id = ('%s:%d'):format(part, i), button = locale(answer.text) .. (ok and '' or (' (%s)'):format(why)), off = not ok and why or nil }
    end
    return { title = person.name, text = locale(node.text), rows = rows }
end

---@param src integer
---@param person table
---@param picked string
local function choose(src, person, picked)
    local part, index = picked:match('^(.+):(%d+)$')
    index = tonumber(index) --[[@as integer]]
    local answer = Config.Talk[person.id][part].answers[index]
    local ok, why = Can.check(src, answer.needs)
    if not ok then return window(src, person, part), why end
    local mark = key(src, person, part, index)
    if answer.every then
        if Cooldown.left(mark) > 0 then return window(src, person, part) end
        Cooldown.start(mark, answer.every)
    end

    ok, why = Reward.take(src, answer.price, 'people ' .. person.id)
    local got
    if ok then
        ok, got = Reward.give(src, answer.reward, 'people ' .. person.id)
        if not ok then
            Reward.refund(src, answer.price, 'people ' .. person.id)
            why = got
        end
    end
    if not ok then
        if answer.every then Cooldown.clear(mark) end
        return window(src, person, part), why
    end

    local says = answer.says and locale(answer.says) or got ~= '' and got or nil
    for word, fn in pairs(words) do
        if answer[word] ~= nil then says = fn(src, answer[word], person) or says end
    end
    return answer.goes and window(src, person, answer.goes), says, true
end

RegisterNetEvent('{{name}}:talk', function(id)
    local src = source
    local person = type(id) == 'string' and persons[id]
    if not person or not Guard.allow(src, 'talk', 1, 3) or not Framework.charId(src) or not Guard.near(src, person.coords.xyz, REACH) then return end
    local first = window(src, person, 'start')
    if not first then return print(('^3%s has no text: add %s = { start = ... } to Config.Talk^7'):format(person.name, id)) end
    Menu.show(src, first, function(_, picked) return choose(src, person, picked --[[@as string]]) end, { coords = person.coords.xyz, distance = REACH })
end)

local lists = {}
for _, talk in pairs(Config.Talk) do
    for _, node in pairs(talk) do
        for _, answer in ipairs(node.answers) do
            lists[#lists + 1] = answer.price
            lists[#lists + 1] = answer.reward
        end
    end
end
Reward.expect('people', lists)

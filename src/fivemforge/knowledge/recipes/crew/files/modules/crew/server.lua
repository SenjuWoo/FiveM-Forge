-- Who works together. A crew lives as long as its people are on the server; the first one leads it.
--   Crew.of(src)          list of player ids, src included; only src without a crew
--   Crew.leader(src)      id of the one who leads
--   Crew.same(a, b)
Crew = {}

local crews = {} ---@type table<integer, integer[]> member = the list all of them share
local asked = {} ---@type table<integer, integer> guest = who asked

---@param src integer
---@return integer[]
function Crew.of(src) return crews[src] or { src } end

---@param src integer
---@return integer
function Crew.leader(src) return Crew.of(src)[1] end

---@param a integer
---@param b integer
---@return boolean
function Crew.same(a, b) return a == b or crews[a] ~= nil and crews[a] == crews[b] end

---@param src integer
---@return string
local function nameOf(src) return Framework.charName(src) or ('ID %d'):format(src) end

---@param list integer[]
---@param key string
---@param who string
local function tell(list, key, who)
    for _, member in ipairs(list) do TriggerClientEvent('ox_lib:notify', member, { description = locale(key, who), type = 'inform' }) end
end

---@param src integer
local function leave(src)
    local list = crews[src]
    if not list then return end
    tell(list, 'crew_left', nameOf(src))
    crews[src] = nil
    for i, member in ipairs(list) do
        if member == src then table.remove(list, i) break end
    end
    if #list == 1 then crews[list[1]] = nil end
end

---@param src integer
---@return table
local function window(src)
    local list, rows = Crew.of(src), {}
    local leads = list[1] == src
    for i, member in ipairs(crews[src] and list or {}) do
        rows[#rows + 1] = {
            id = ('remove:%d'):format(member), title = nameOf(member), text = locale(i == 1 and 'crew_leader' or 'crew_member'),
            button = leads and member ~= src and locale('crew_remove'), tone = 'stop',
        }
    end
    if #list < Config.Crew.most and leads then
        for _, player in ipairs(GetPlayers()) do
            local other = tonumber(player) --[[@as integer]]
            if other ~= src and not crews[other] and Guard.near(other, GetEntityCoords(GetPlayerPed(src)), Config.Crew.distance, GetPlayerRoutingBucket(src)) then
                rows[#rows + 1] = { id = ('ask:%d'):format(other), title = nameOf(other), text = locale('crew_near'), button = locale('crew_invite') }
            end
        end
    end
    if crews[src] then rows[#rows + 1] = { id = 'leave', button = locale('crew_leave'), tone = 'stop' } end
    return { title = locale('crew_title'), text = not crews[src] and locale('crew_alone') or nil, rows = rows }
end

---@param src integer
---@param guest integer
local function join(src, guest)
    local list = crews[src] or { src }
    if crews[guest] or list[1] ~= src or not GetPlayerName(src) then return end
    if #list >= Config.Crew.most then return TriggerClientEvent('ox_lib:notify', guest, { description = locale('crew_full'), type = 'error' }) end
    list[#list + 1] = guest
    crews[src], crews[guest] = list, list
    tell(list, 'crew_joined', nameOf(guest))
end

---@param src integer
---@param guest integer
local function ask(src, guest)
    asked[guest] = src
    Menu.show(guest, {
        title = locale('crew_title'), text = locale('crew_question', nameOf(src)),
        rows = { { id = 'yes', button = locale('crew_yes'), tone = 'go' }, { id = 'no', button = locale('crew_no') } },
    }, function(_, answer)
        if answer == 'yes' and asked[guest] == src then join(src, guest) end
        asked[guest] = nil
        return nil
    end)
end

RegisterCommand(Config.Crew.command, function(src)
    if src == 0 or not Framework.charId(src) then return end
    Menu.show(src, window(src), function(_, picked)
        if picked == 'leave' then
            leave(src)
            return nil
        end
        local what, id = tostring(picked):match('^(%a+):(%d+)$')
        local other = tonumber(id) --[[@as integer]]
        if what == 'remove' and Crew.leader(src) == src and Crew.same(src, other) then leave(other) end
        if what == 'ask' and not crews[other] and GetPlayerName(other) and Guard.near(other, GetEntityCoords(GetPlayerPed(src)), Config.Crew.distance, GetPlayerRoutingBucket(src))
            and Guard.allow(other, 'crewAsked', 0.1, 3) then -- nobody is asked again and again
            ask(src, other)
            return window(src), locale('crew_asked', nameOf(other)), true
        end
        return window(src)
    end)
end, false)

AddEventHandler('playerDropped', function()
    leave(source)
    asked[source] = nil
end)
